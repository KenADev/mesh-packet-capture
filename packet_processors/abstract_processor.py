
from abc import (ABC, abstractmethod)


class AbstractPacketProcessor(ABC):
    def __init__(self):
        pass

    @abstractmethod
    def process_packet(self, packet: dict) -> bool:
        return False


