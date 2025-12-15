import sys, os
import argparse
from mesh_packet_capture import MeshPacketCapture
from packet_processors.console_processor import ConsolePacketProcessor
from packet_processors.json_capture_processor import JsonFileCapturePacketProcessor
from packet_processors.bot_processor import BotPacketProcessor
from packet_processors.traceroute_initiator import TraceRouteInitiator
from packet_processors.traceroute_console_processor import TraceRouteConsolePacketProcessor
from packet_processors.traceroute_neo4j_processor import TraceRouteNeo4JProcessor
from packet_processors.potatomesh_ingestor import PotatoMeshIngestor


parser = argparse.ArgumentParser(description='Meshtastic Network Analyzer / Packet Tracer')
parser.add_argument('--hostname', help='IP address of meshtastic node')
parser.add_argument('--serial', help='Serial port of meshtastic node')
args = parser.parse_args()


try:
    interface = MeshPacketCapture.create_interface(hostname=args.hostname, serial_device=args.serial)
    cap = MeshPacketCapture(interface)

    ## PACKET PROCESSORS
    ## Comment out the ones you don't want to use!
    ## Customize the arguments of the ones you want to use.

    ## Console Packet Processor ##
    #  Prints summary of captured packets to the console
    cap.attach_capture_backend(ConsolePacketProcessor(interface))

    ## JSON File Capture ##
    #  Logs all packets to a JSON file (see class for config options)
    cap.attach_capture_backend(JsonFileCapturePacketProcessor())

    ## Simple Message Bot ##
    #  Responds to /PING and /HELP messages.
    #  Example for easily adding custom bot functionality.
    cap.attach_capture_backend(BotPacketProcessor(interface))

    ## TraceRoute Initiator ##
    #  Watches for packets from unknown nodes and sends traceroutes to them.
    #  Also traceroutes known nodes at regular intervals.
    #  Traces routes are queued and sent out every 35 seconds to avoid flooding the network.
    ## Config Options:
    #    queue_size:
    #      Max size of trace route queue, drops new traceroutes if exhausted
    #    traceroute_node_max_every_seconds:
    #      Max interval for sending traceroutes to the same node
    #    traceroute_min_interval_seconds
    #      Min interval for sending out successive traceroutes to any node
    ## Note: ONLY initiates traceroutes, does NOT process them!
    #       Use TraceRouteConsoleProcessor or TraceRouteNeo4JProcessor for that!
    cap.attach_capture_backend(TraceRouteInitiator(interface))

    ## TraceRoute Console Processor ##
    # Displays traceroute results in the console
    # (indentation argument is used for aligning it with the output of the console processor)
    cap.attach_capture_backend(TraceRouteConsolePacketProcessor(interface, indentation=16))

    ## PotatoMesh Ingestor ##
    #   Ingests captured packets into a PotatoMesh server instance.
    #   Reuses the interface we created above.
    #   Clone the PotatoMesh repository and point the PotatoMeshIngestor to its 'data/' folder.
    ##  Required Arguments:
    #    ingestor_module_path: Path to PotatoMesh reposiotory 'data/' folder
    #                          You need to clone the PotatoMesh repository for this to work!
    ##  Required environment variables:
    #     INSTANCE_DOMAIN: "http://potatomesh.local:8080"
    #     API_TOKEN: Your PotatoMesh API Token
    #     DEBUG: "1" to enable debug output
    #   If no env vars provided, the potato-mesh ingestor will run in offline mode!
    ##  More info:
    #     https://github.com/l5yth/potato-mesh?tab=readme-ov-file#python-ingestor
    cap.attach_capture_backend(PotatoMeshIngestor(interface, ingestor_module_path=os.path.join(os.path.dirname(os.path.realpath(__file__)), "../potato-mesh/data/")))

    ## TraceRoute Neo4J Processor ##
    #  Ingests traceroute results into a Neo4J Graph Database
    #  Required environment variables:
    #     NEO4J_URL: e.g. "neo4j://localhost:7687"
    #     NEO4J_AUTH: e.g. "neo4j/testtest" (username/password)
    #     NEO4J_DATABASE: "neo4j" (optional, defaults to "neo4j")
    #  Neo4J Graph Database can be accessed via http://localhost:7474
    #  Some useful Neo4J queries:
    #  All Nodes:
    #    MATCH p=(a)-[r]->(b) RETURN p;
    #  Last 30 Minutes:
    #    MATCH p=(a)-[r]->(b) WHERE r.lastSeen >= datetime() - duration("PT30M") RETURN p;
    #  All Direct Bidirectional Nodes:
    #    MATCH p=(a)-[r*1]->(b)-[z*1]->(a) WHERE a.nodeId = "!12abcdef" OR b.nodeId = "!12abcdef" RETURN p;
    cap.attach_capture_backend(TraceRouteNeo4JProcessor(
        interface,
        neo4j_url=os.getenv("MY_NEO4J_URL", "neo4j://localhost:7687"),
        neo4j_auth=os.getenv("NEO4J_AUTH", "neo4j/testtest"),
        neo4j_database=os.getenv("MY_NEO4J_DATABASE", "neo4j")))


    # Start Packet Capture
    cap.start_capture()
    cap.main_loop()



except KeyboardInterrupt:
    print("User pressed CTRL+C, exiting...", file=sys.stderr)
    exit(0)


