# Mesh Packet Capture

Lightweight and extensible [Meshtastic®](https://meshtastic.org/) packet capture service.

- Capture packets from your Meshtastic Node (via Serial or TCP connection)
- Write JSON captures to disk, print human-readable console logs, run a small bot and optionally ingest data into Potato-Mesh.
- Send TraceRoutes to new nodes and build a node map using a Neo4J database.
- Use the included packet processors or easily create your own (for bots, ...)


## Included packet processors

- [ConsolePacketProcessor](packet_processors/console_processor.py)
  - Prints information about all received packets to console
- [JsonFileCapturePacketProcessor](packet_processors/json_capture_processor.py)
  - Writes all captures packets to a JSON file
- [BotPacketProcessor](packet_processors/bot_processor.py)
  - A simple chatbot that can react to incoming messages (e.g., responds to `/PING)` with signal strenght information)
- [TraceRouteInitiator](packet_processors/traceroute_initiator.py)
  - Sends out traceroutes to new nodes for discovering their routes. With configureable intervals for tracing existing nodes.
- [TraceRouteConsolePacketProcessor`](packet_processors/traceroute_console_processor.py)
  - Displays a simple visualization of received TraceRoute packages in the console
- [TraceRouteNeo4JProcessor](packet_processors/traceroute_neo4j_processor.py)
  - Store received traceroute packets in a [Neo4J graph database](https://neo4j.com/product/neo4j-graph-database/) for visualization
- [PotatoMeshIngestor](packet_processors/potatomesh_ingestor.py)
  - Integrates with the [PotatoMesh Python Ingestor](https://github.com/l5yth/potato-mesh?tab=readme-ov-file#python-ingestor), for forwarding packets to a PotatoMesh instance


The [main.example.py](main.example.py) script includes usage examples for all processors.

## Requirements
- Python 3.10+
- Or use the included Docker-Compose setup (see below)

# Run Mesh Packet Capture
For running the Mesh Packet Capture service, there are two options:
* Option A: In a Python Virtual Environment (requires Python 3.10+)
* Option B: As Docker Container with Docker-Compose

Note: Before you can run the service, you have to create your own `main.py` file!

## Prepare Custom main.py File
Simply copy the `main.example.py` file and rename it to `main.py`.  
It must be stored in the same directory as the `main.example.py` file.

Comment out the processors you don't want to use and optionally customize the ones you want to use.  
Also read the comments about required environment variables for some processors!

## Option A: Run locally in Python Virtual Environment
1. Create and activate a virtualenv (optional)
   - `python -m venv .venv`
   - `source .venv/bin/activate` (Unix)
   - `source .venv/Scripts/activate` (Windows)
2. Install dependencies:
   - `pip install -r requirements.unix.txt` (Unix)
   - `pip install -r requirements.windows.txt` (Windows)
3. Run Mesh Packet Capture:
   - `python main.py` (Auto-detect serial device)
   - `python main.py --hostname 192.168.12.34` (TCP)
   - `python main.py --serial /dev/ttyUSB0` (Serial Device)

## Option B: Run with Docker Compose
The repo includes a [docker-compose.example.yaml](docker-compose.example.yaml) file to run the Mesh Packet Capture service in a docker container.  

You have to copy the following files and customize their settings as needed:
```bash
cp ./docker-compose.example.yaml ./docker-compose.yaml
cp ./docker.example.env ./docker.env
```

If you don't need Neo4J or Potato-Mesh, you can just comment it out from your `docker-compose.yaml` and `docker.env` files!


**Start the Docker Compose Container:**
- Initally, run `docker compose build --no-cache` for building the docker image
  - Do this every time you change a python file other than main.py
- `docker compose up -d --force-recreate` to start the container (`-d` = "detached" in the background)
- Run `docker compose logs -f` to see the logs / console output
  - Optionally append `--no-log-prefix` for cleaner console output
- Run `docker compose down` to stop the service


# Build your own Packet Processors
In the `packet_processors/` directory you find the base class for processors, `AbstractPacketProcessor`.  
For building your own processor, simply create a new class that inherits the  `AbstractPacketProcessor`.

The `process_packet` method is called every time a new packet is captured by the Mesh Packet Capture service, here you can integrate your custom logic.

You can also perform some startup logic in the `__init__` method or register variables if you need to perform stateful operations.  
If you need perform asynchronous logic (like running something every 5 minutes), consider using a Thread, otherwise your logic will block the other packet processors.
