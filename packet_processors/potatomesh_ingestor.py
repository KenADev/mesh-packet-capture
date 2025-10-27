import os
import sys
from threading import Thread
from packet_processors.abstract_processor import AbstractPacketProcessor


class PotatoMeshIngestor(AbstractPacketProcessor):

    def __init__(self, interface, ingestor_module_path, DEBUG=False):
        self.interface = interface
        self.DEBUG = DEBUG

        # Hack for importing potatomesh ingestor from different path
        # Note: ingestor_module_path must be pointing to the data-directory inside the potato-mesh repository folder!
        try:
            module_path =  os.path.realpath(ingestor_module_path)
            if os.path.isdir(module_path) is False:
                raise ValueError(f"Provided Potato-Mesh path not found: {ingestor_module_path} ({module_path})")
        except Exception as e:
            raise ValueError(f"Provided Potato-Mesh path invalid: {ingestor_module_path} - {e.__class__.__name__}: {str(e)}")
        sys.path.append(module_path)
        import mesh as potatomesh

        # Monkey-Patch PubSub Subscription method of PotatoMesh
        # We must use our own process_packet method here, as double-subscriptions would cause lost packets...
        def daemon_subscribe_receive_topics_patched():
            if DEBUG: print("USING MONKEY-PACKED _subscribe_receive_topics!", file=sys.stderr)
            sub = [topic for topic in potatomesh.daemon._RECEIVE_TOPICS]
            return sub
        potatomesh.daemon._subscribe_receive_topics = daemon_subscribe_receive_topics_patched

        # Monkey-Patch _close_interface (prevent PotatoMesh to close interface)
        def daemon_close_interface_patched(_):
            if DEBUG: print("PREVENTED POTATOMESH TO CLOSE INTERFACE", file=sys.stderr)
            pass
        potatomesh.daemon._close_interface = daemon_close_interface_patched

        self.potatomesh = potatomesh
        # Start PotatoMesh as thread
        self.pm_thread = Thread(target=self.potatomesh.main, args=(interface,), daemon=True)
        self.pm_thread.start()
        print("LAUNCHED POTATO-MESH", file=sys.stderr)


    def process_packet(self, packet):
        if self.DEBUG: print("PROCESSING PACKET WITH POTATO MESH", file=sys.stderr)
        self.potatomesh.handlers.on_receive(packet, self.interface)
        return True

    def join_thread(self):
        self.pm_thread.join()
