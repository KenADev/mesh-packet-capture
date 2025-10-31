import time
import datetime
import os, sys
import json
import google.protobuf
from packet_processors.abstract_processor import AbstractPacketProcessor
from meshtastic import (portnums_pb2, mesh_pb2, telemetry_pb2)
from utils import (node_num_to_id, get_node_names_by_num)
from neo4j import GraphDatabase


class TraceRouteNeo4JProcessor(AbstractPacketProcessor):


    def __init__(self, interface, neo4j_url, neo4j_auth, neo4j_database="neo4j", DEBUG=False):
        self.DEBUG = DEBUG
        self.interface = interface
        self.neo4j_url = neo4j_url
        neo4j_username = "".join(neo4j_auth.split("/")[:1])
        neo4j_password = "/".join(neo4j_auth.split("/")[1:])
        self.neo4j_auth = (neo4j_username, neo4j_password)
        self.neo4j_database = neo4j_database
        try:
            with GraphDatabase.driver(self.neo4j_url, auth=self.neo4j_auth) as neo4jDB:
                neo4jDB.verify_connectivity()
                # Apply DB Preconditions
                neo4jDB.execute_query("CREATE CONSTRAINT unique_nodeId IF NOT EXISTS FOR (n:Node) REQUIRE n.nodeId IS UNIQUE;", database_=self.neo4j_database)
                # neo4jDB.execute_query("CREATE CONSTRAINT unique_nodeId IF NOT EXISTS FOR (n:Node) REQUIRE n.nodeId IS UNIQUE;")

        except Exception as e:
            print("NEO4J-ERROR: NEO4J Driver Error: ", e, file=sys.stderr)
            raise e

    def process_packet(self, packet):
        portNum = packet["raw"].decoded.portnum

        if portNum != portnums_pb2.PortNum.TRACEROUTE_APP:
            return False

        UNK_SNR = -128 # Value representing unknown SNR

        routeDiscovery = mesh_pb2.RouteDiscovery()
        routeDiscovery.ParseFromString(packet["decoded"]["payload"])
        asDict = google.protobuf.json_format.MessageToDict(routeDiscovery)

        route_list = []

        node_shortName, node_longName = get_node_names_by_num(self.interface, packet["to"])
        route_list.append({
            "nodeId": node_num_to_id(packet["to"]),
            "nodeNum": packet["to"],
            "nodeCallsign": node_shortName,
            "nodeName": node_longName,
            "rxSNR": None, })

        # SNR list should have one more entry than the route, as the final destination adds its SNR also
        lenTowards = 0 if "route" not in asDict else len(asDict["route"])
        snrTowardsValid = "snrTowards" in asDict and len(asDict["snrTowards"]) == lenTowards + 1
        if lenTowards > 0: # Loop through hops in route and add SNR if available
            for idx, nodeNum in enumerate(asDict["route"]):
                node_shortName, node_longName = get_node_names_by_num(self.interface, nodeNum)
                route_list.append({
                    "nodeId": node_num_to_id(nodeNum),
                    "nodeNum": nodeNum,
                    "nodeCallsign": node_shortName,
                    "nodeName": node_longName,
                    "rxSNR": round(asDict["snrTowards"][idx] / 4, 2) if snrTowardsValid and asDict["snrTowards"][idx] != UNK_SNR else None, })
        # End with origin of response
        node_shortName, node_longName = get_node_names_by_num(self.interface, packet["from"])
        route_list.append({
            "nodeId": node_num_to_id(packet["from"]),
            "nodeNum": packet["from"],
            "nodeCallsign": node_shortName,
            "nodeName": node_longName,
            "rxSNR": round(asDict["snrTowards"][-1] / 4, 2) if snrTowardsValid and asDict["snrTowards"][-1] != UNK_SNR else None })


        ### BACKWARD
        # Only if hopStart is set and there is an SNR entry (for the origin) it's valid, even though route might be empty (direct connection)
        lenBack = 0 if "routeBack" not in asDict else len(asDict["routeBack"])
        backValid = "hopStart" in packet and "snrBack" in asDict and len(asDict["snrBack"]) == lenBack + 1
        if backValid:
            # NOTE: from-Node is not added to route_list here, as it would be a duplicate!

            if lenBack > 0: # Loop through hops in routeBack and add SNR if available
                for idx, nodeNum in enumerate(asDict["routeBack"]):
                    node_shortName, node_longName = get_node_names_by_num(self.interface, nodeNum)
                    route_list.append({
                        "nodeId": node_num_to_id(nodeNum),
                        "nodeNum": nodeNum,
                        "nodeCallsign": node_shortName,
                        "nodeName": node_longName,
                        "rxSNR": round(asDict["snrBack"][idx] / 4, 2) if asDict["snrBack"][idx] != UNK_SNR else None })

            # End with destination of response (us)
            node_shortName, node_longName = get_node_names_by_num(self.interface, packet["to"])
            route_list.append({
                "nodeId": node_num_to_id(packet["to"]),
                "nodeNum": packet["to"],
                "nodeCallsign": node_shortName,
                "nodeName": node_longName,
                "rxSNR": round(asDict["snrBack"][-1] / 4, 2) if asDict["snrBack"][-1] != UNK_SNR else None, })
        if self.DEBUG is True:
            print(json.dumps(route_list, indent=2))

        return self.__store_trace_neo4j(route_list)

    def __store_trace_neo4j(self, trace: list[dict]):
        try:
            with GraphDatabase.driver(self.neo4j_url, auth=self.neo4j_auth) as neo4jDB:
                neo4jDB.verify_connectivity()

                timestamp_ms = round(time.time()*1000)
                traceLen = len(trace)
                for i in range(traceLen):
                    if i == 0:
                        continue
                    prevNode = trace[i-1]
                    thisNode = trace[i]
                    if thisNode["nodeNum"] == 0xffffffff or prevNode["nodeNum"] == 0xffffffff:
                        # Ignore any unknown Nodes!
                        continue
                    neo4jDB.execute_query("""
                    MERGE (a:Node {nodeId: $a_nodeId, nodeNum: $a_nodeNum})
                    ON CREATE SET a.callsign = $a_nodeCallsign,
                                    a.name = $a_nodeName,
                                    a.lastSeen = datetime({epochmillis: $timestamp_ms }),
                                    a.counter = 1
                    ON MATCH SET  a.callsign = $a_nodeCallsign,
                                    a.name = $a_nodeName,
                                    a.lastSeen = datetime({epochmillis: $timestamp_ms }),
                                    a.counter = a.counter + 1
                    MERGE (b:Node {nodeId: $b_nodeId, nodeNum: $b_nodeNum})
                    ON CREATE SET   b.callsign = $b_nodeCallsign,
                                    b.name = $b_nodeName,
                                    b.lastSeen = datetime({epochmillis: $timestamp_ms }),
                                    b.counter = 1
                    ON MATCH SET  b.callsign = $b_nodeCallsign,
                                    b.name = $b_nodeName,
                                    b.lastSeen = datetime({epochmillis: $timestamp_ms }),
                                    b.counter = b.counter + 1
                    MERGE (a)-[r:SENDS_TO]->(b)
                    ON CREATE SET r.fromId = a.nodeId,
                                    r.toId = b.nodeId,
                                    r.rxSNR = $b_rxSNR,
                                    r.lastSeen = datetime({epochmillis: $timestamp_ms }),
                                    r.counter = 1
                    ON MATCH SET  r.rxSNR = $b_rxSNR,
                                    r.lastSeen = datetime({epochmillis: $timestamp_ms }),
                                    r.counter = r.counter + 1
                    """,
                    **{"a_"+k: v for k, v in prevNode.items()},
                    **{"b_"+k: v for k, v in thisNode.items()},
                    timestamp_ms = timestamp_ms,
                    database_=self.neo4j_database)
                return True
        except Exception as e:
            print("NEO4J-ERROR: NEO4J Driver not connected: ", e, file=sys.stderr)
            raise e


