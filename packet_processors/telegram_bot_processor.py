
import os, sys
import json
import time
from threading import Thread
from queue import Queue
import asyncio
from telegram import (
    Update,
    BotCommand,
)

from telegram.ext import (
    Application,
    ApplicationBuilder,
    ContextTypes,
    CommandHandler,
    MessageHandler,
    filters
)
from packet_processors.abstract_processor import AbstractPacketProcessor
from meshtastic import (portnums_pb2, mesh_pb2, telemetry_pb2, channel_pb2)
from utils import (
    node_num_to_id,
    get_node_names_by_id,
    get_iso_date_string,
    SizeLimitedDict)



class TelegramBot(AbstractPacketProcessor):
    def __init__(self, interface, bot_token, allowed_users_list, chat_id_file="./bot_chat_ids.json"):
        self.interface = interface
        self.bot_token = bot_token
        self.allowed_users_list = allowed_users_list
        self.chat_id_file_path = os.path.join(os.path.abspath(os.path.dirname(chat_id_file)), os.path.basename(chat_id_file))

        self.__ensure_chat_id_file()
        self._chat_id_list = self.__load_chat_ids() # user_id (str) -> chat_id (int)

        self.app = self._create_bot_app()
        self.bot_loop = None # Will be set in post_init

        self._send_msg_queue = Queue()

        self.forwarded_mesh_message_metadata = SizeLimitedDict(maxsize=50) # (msg_obj.chat_id, msg_obj.message_id) -> dict
        self.send_mesh_message_id_for_telegram_msg_id = SizeLimitedDict(maxsize=15) # sentMsgId -> telegramMsgObj

        self.msg_status_pending_str = "Status: Pending ⏳" # TODO: Don't use self. variable for this...

        # Start Telegram Daemon Thread
        self.thread = Thread(target=self._run_in_thread, daemon=True)
        self.thread.start()

        self.msg_queue_thread = Thread(target=self.__telegram_message_dispatcher_thread, daemon=True)
        self.msg_queue_thread.start()

    def _run_in_thread(self,): # Note: This will block

        # self.app = self._create_bot_app()
        print("Telegram Bot is running...", file=sys.stderr)
        self.app.run_polling(allowed_updates=Update.ALL_TYPES, stop_signals=[])

    async def __app_post_init(self, app: Application):
        self.bot_loop = asyncio.get_running_loop()
        await self._set_known_commands(app)

    async def _set_known_commands(self, app: Application):
        # This will be shown as recommendaitons when user types "/"
        self.known_commands = [
            BotCommand("start", "Start the bot and subscribe to mesh messages"),
            BotCommand("info", "Show bot and node information"),
            BotCommand("subscribe", "Subscribe to mesh messages"),
            BotCommand("unsubscribe", "Unsubscribe from mesh messages"),
            BotCommand("help", "Show help information"),
            BotCommand("msg", "Send message to node or channel"),
            BotCommand("tracert", "Send traceroute to node"),
            BotCommand("nodelist", "List nodes"),
            BotCommand("nodeinfo", "Info about node"),

        ]
        await app.bot.set_my_commands(self.known_commands)

    def _create_bot_app(self):
        appBuilder = Application.builder().token(self.bot_token)
        appBuilder = appBuilder.post_init(self.__app_post_init)
        app = appBuilder.build()

        app.add_handler(CommandHandler("start", self._start_command))
        app.add_handler(CommandHandler("info", self._info_command))
        app.add_handler(CommandHandler("subscribe", self._subscribe_command))
        app.add_handler(CommandHandler("unsubscribe", self._unsubscribe_command))
        app.add_handler(CommandHandler("help", self._help_command))
        app.add_handler(CommandHandler("msg", self._msg_command))

        # Arbitrary messages
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_arbitrary_message))
        return app

    def __ensure_chat_id_file(self):
        if os.path.isfile(self.chat_id_file_path) is False:
            # Initialize empty chat ID file
            with open(self.chat_id_file_path, "w") as f:
                f.write("[]")

    def __load_chat_ids(self):
        with open(self.chat_id_file_path, "r") as f:
            data = json.load(f)
        self._chat_id_list = data
        return data

    def __add_chat_id(self, chat_id) -> bool:
        # retuns False if user was known, True if new user
        if chat_id not in self._chat_id_list:
            self._chat_id_list.append(chat_id)
            with open(self.chat_id_file_path, "w") as f:
                json.dump(self._chat_id_list, f, indent=4)
            return True
        return False

    def _is_user_subscribed(self, update: Update) -> bool:
        return update.effective_chat.id in self._chat_id_list

    async def block_unauthorized_user(self, update: Update) -> bool:
        if update.effective_user.id not in self.allowed_users_list:
            await update.message.reply_text(f"❌ You are not authorized to use this bot! (User ID: {update.effective_user.id})")
            return True
        return False


    # Can be used to send mssages from OUTSIDE the bot context/thread without repyling to prior user interaction
    def _queue_telegram_message_dispatch(self, **kwargs):
        self._send_msg_queue.put(kwargs)

    async def __send_message_async(self, **msg_params):
        store_metadata = None
        if "store_metadata" in msg_params:
            store_metadata = msg_params.pop("store_metadata")
        msg_obj = await self.app.bot.send_message(**msg_params)
        if store_metadata is not None:
            self.forwarded_mesh_message_metadata[(msg_obj.chat_id, msg_obj.message_id)] = store_metadata
            # print("STORAGE:", self.forwarded_mesh_message_metadata)
        return msg_obj

    def __telegram_message_dispatcher_thread(self,):
        print("Telegram Message Dispatcher Thread started...", file=sys.stderr)
        while True:
            try:
                msg_params = self._send_msg_queue.get(block=True, timeout=None) # Blocking wait
                print(f"Dispatching Telegram message:", msg_params["text"], file=sys.stderr)
                max_retries = 5
                was_sent = False
                for i in range(1, max_retries+1):
                    if self.bot_loop is None:
                        time.sleep(5)
                        print(f"WARN: Retrying sending Telegram message! Telegram Bot Loop not ready yet ... ({i}/{max_retries})", file=sys.stderr)
                        continue
                    self.bot_loop.call_soon_threadsafe(
                        lambda: self.app.create_task(
                            # self.app.bot.send_message(**msg_params)
                            self.__send_message_async(**msg_params)
                        )
                    )
                    was_sent = True
                    break
                if was_sent is False:
                    print(f"ERROR: Failed to send Telegram message after {max_retries} retries! Bot loop not ready.", file=sys.stderr)
            except Exception as e:
                print(f"ERROR: Exception in Telegram message dispatcher thread: {e}", file=sys.stderr)

    def __telegram_message_edit_text(self, chat_id, message_id, new_text):
        self.bot_loop.call_soon_threadsafe(
            lambda: self.app.create_task(
                self.app.bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=new_text,
                parse_mode="HTML"
                )
            )
        )


    def broadcast_telegram_message(self, *args, store_metadata=None, **kwargs):
        if len(self._chat_id_list) == 0:
            print("WARN: No subscribed users to broadcast Telegram message to!", file=sys.stderr)
            return False
        if len(args) == 1 and 'text' not in kwargs:
            kwargs['text'] = args[0]
        elif len(args) > 1:
            raise ValueError("ERROR: broadcast_telegram_message accepts at most one positional argument (text)!")

        for chat_id in self._chat_id_list:
            # Add messages to queue
            self._queue_telegram_message_dispatch(chat_id=chat_id, store_metadata=store_metadata, **kwargs)

    ##
    ## Command Handlers
    ##

    async def _start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if await self.block_unauthorized_user(update):
            return # blocked

        await update.message.reply_text(
            f"Hello {update.effective_user.first_name}!\n" + \
            "I am the Telegram Bot for [NODE_NAME_SHORT] NODE_NAME_LONG (NODE_ID).\n" + \
            "Type /help to see what I can do for you.\n")
        await self._subscribe_command(update, context)


    async def _info_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if await self.block_unauthorized_user(update):
            return # blocked

        await update.message.reply_text(
            f"Hello {update.effective_user.first_name}!\n" + \
            "Connected to Node: [NODE_NAME_SHORT] NODE_NAME_LONG (NODE_ID)\n" + \
            f"Subscription status: {'Subscribed ✅' if self._is_user_subscribed(update) else 'Not Subscribed ⚠️'}\n")
        await self._subscribe_command(update, context)

    async def _subscribe_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if await self.block_unauthorized_user(update):
                return # blocked
        isNewUser = self.__add_chat_id(update.effective_chat.id)
        if isNewUser:
            await update.message.reply_text("You successfully subscribed to mesh messages of NODE_ID. ✅")
        else:
            await update.message.reply_text("You are already subscribed to NODE_ID. ✅")

    async def _unsubscribe_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if await self.block_unauthorized_user(update):
                return # blocked
        chat_id = update.effective_chat.id
        if chat_id in self._chat_id_list:
            self._chat_id_list.remove(chat_id)
            with open(self.chat_id_file_path, "w") as f:
                json.dump(self._chat_id_list, f, indent=4)
            await update.message.reply_text("You unsubscribed from mesh messages of NODE_ID. ✅")
        else:
            await update.message.reply_text("You are not subscribed to NODE_ID. ⚠️")

    async def _help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if await self.block_unauthorized_user(update):
                return # blocked
        cmd_str = "I am the Telegram Bot for NODE_ID 🤖\n"
        cmd_str += "The following commands are available:\n"
        for cmd in self.known_commands:
            cmd_str += f"/{cmd.command}\t  {cmd.description}\n"
        await update.message.reply_text(cmd_str)

    async def _msg_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        if await self.block_unauthorized_user(update):
                return # blocked
        # context.args is a list of arguments after the command
        args = context.args  # automatically splits by space
        if len(args) < 2:
            await update.message.reply_text("Usage: /msg <ChannelNr|NodeId> <Message>")
            return

        receiver, message = args[0], " ".join(args[1:])

        await update.message.reply_text(f"Sending Message to {receiver}:\n{message}")

    # Non Command Messages

    async def _handle_arbitrary_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        user_text = update.message.text
        if update.effective_message.reply_to_message is None:
            await update.message.reply_text(f"You said: {user_text}")
            return
        # This is a reply to a previous message
        reply_for = update.effective_message.reply_to_message
        if (reply_for.chat_id, reply_for.message_id) in self.forwarded_mesh_message_metadata:
            mesh_metadata = self.forwarded_mesh_message_metadata[(reply_for.chat_id, reply_for.message_id)]
            packet = mesh_metadata["packet"]
            meshPacket: mesh_pb2.MeshPacket = packet["raw"]
            msg_text = f"Replying with Message:\n<blockquote>{user_text}</blockquote>\n"
            if packet['toId'] == '^all':
                chanInfo: channel_pb2.Channel = self.interface.localNode.getChannelByChannelIndex(meshPacket.channel)
                msg_text += f"To:   Channel #{meshPacket.channel} {chanInfo.settings.name} 📢 \n"
            else:
                msg_text += f"To:   {packet['fromId']} (Private) 💬 \n"
            msg_text += self.msg_status_pending_str

            sentTelegramMsg = await update.message.reply_text(text=msg_text, parse_mode='HTML', reply_to_message_id=reply_for.message_id)
            self._reply_to_mesh_packet(packet, user_text, sentTelegramMsg)
        else:
            await update.message.reply_text(f"Sorry, I didn't understand what you want to reply to!")
            # time.sleep(5)
            # await out.edit_text(out.text + " XXX")

    ##
    ## Incoming Meshtastic Packet Processing
    ##

    def _reply_to_mesh_packet(self, reqPacket: dict, replyText: str, sentTelegramMsg=None) -> int:
        reqMeshPacket: mesh_pb2.MeshPacket = reqPacket["raw"]
        xtra_attr = {}
        isPrivateMessage = (reqPacket['toId'] != '^all')
        if isPrivateMessage is False:
            # Message was in channel, send back to channel
            print(get_iso_date_string(), f"[{reqMeshPacket.id}]", f"Replying to {reqPacket['fromId']} via Channel #{reqMeshPacket.channel}")
            xtra_attr["channelIndex"] = reqMeshPacket.channel
        else:
            # Message was private, send back private
            print(get_iso_date_string(), f"[{reqMeshPacket.id}]", f"Replying to #{reqPacket['fromId']} directly")
            xtra_attr["destinationId"] = reqPacket['fromId']

        sentPacket = self.interface.sendData(
            replyText.encode("utf-8"),
            wantAck=True,
            portNum = portnums_pb2.PortNum.TEXT_MESSAGE_APP,
            replyId = reqMeshPacket.id,
            onResponse=self._on_meshmessage_receive_response_ack,
            onResponseAckPermitted=True,
            **xtra_attr
            )
        if sentTelegramMsg is not None:
            self.send_mesh_message_id_for_telegram_msg_id[sentPacket.id] = sentTelegramMsg
        return sentPacket.id

    def _on_meshmessage_receive_response_ack(self, packet: dict):
        # print("_on_meshmessage_receive_response_ack")
        meshPacket: mesh_pb2.MeshPacket = packet["raw"]

        portNum = meshPacket.decoded.portnum
        print("_on_meshmessage_receive_response_ack: ", portNum, meshPacket.priority)

        if portNum != portnums_pb2.PortNum.ROUTING_APP or meshPacket.priority not in [mesh_pb2.MeshPacket.Priority.ACK, mesh_pb2.MeshPacket.Priority.UNSET]:
            # UNSET for private messages
            return

        sentMeshMsgId = meshPacket.decoded.request_id
        # print("ROUTING_ACK_MSG: sentMeshMsgId ->", sentMeshMsgId)
        if sentMeshMsgId is None or sentMeshMsgId not in self.send_mesh_message_id_for_telegram_msg_id:
            return
        updateTelegramMsg = self.send_mesh_message_id_for_telegram_msg_id.pop(sentMeshMsgId)

        routingPacket: mesh_pb2.Routing = mesh_pb2.Routing.FromString(meshPacket.decoded.payload)
        if routingPacket.error_reason == mesh_pb2.Routing.Error.NONE:
            print(get_iso_date_string(), f"[{sentMeshMsgId}]", f"Message was Acknowledged!")
            self.__telegram_message_edit_text(updateTelegramMsg.chat_id, updateTelegramMsg.message_id, updateTelegramMsg.text.replace(self.msg_status_pending_str, "Status: Acknowledged ✅"))
            # TODO: Private Message shows acknowleded, even if receiver node offline 
            # TODO: Private Message: Distinguish ACK between "others repeated" and "receiver ACK"
        else:
            print(get_iso_date_string(), f"[{sentMeshMsgId}]", f"WARNING: Message Acknowledgement failed: {mesh_pb2.Routing.Error.Name(routingPacket.error_reason)}")
            self.__telegram_message_edit_text(updateTelegramMsg.chat_id, updateTelegramMsg.message_id, updateTelegramMsg.text.replace(self.msg_status_pending_str, "Status: ERROR " + str(mesh_pb2.Routing.Error.Name(routingPacket.error_reason))) )

    def process_packet(self, packet):
        meshPacket: mesh_pb2.MeshPacket = packet["raw"]
        portNum = meshPacket.decoded.portnum


        senderId = node_num_to_id(packet["from"])
        receiverId = node_num_to_id(packet["to"])
        sender_name_short, sender_name_long = get_node_names_by_id(self.interface, senderId)
        hops = meshPacket.hop_start - meshPacket.hop_limit


        if portNum == portnums_pb2.PortNum.TEXT_MESSAGE_APP:
            msg_text = f"📧 New Message 📧\n"
            msg_text += f"<blockquote>{packet['decoded']['text']}</blockquote>\n"
            msg_text += f"From: [{sender_name_short}] {sender_name_long} ({senderId})\n"
            if packet['toId'] == '^all':
                chanInfo: channel_pb2.Channel = self.interface.localNode.getChannelByChannelIndex(meshPacket.channel)
                # print(dt, f"[{meshPacket.id}]", f"  Channel #{meshPacket.channel} "+ (f"{chanInfo.settings.name} ({channel_pb2.Channel.Role.Name(chanInfo.role)})" if chanInfo.role != channel_pb2.Channel.Role.PRIMARY else f"PRIMARY"))
                msg_text += f"To:   Channel #{meshPacket.channel} {chanInfo.settings.name} 📢 "
            else:
                msg_text += f"To:   Private Message 💬 "
            msg_text += "("+(f"{hops} hops" if hops != 0 else "DIRECT") + ")"
            metadata = {
                "packet": packet,
            }
            self.broadcast_telegram_message(text=msg_text, parse_mode='HTML', store_metadata=metadata)

