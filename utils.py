import datetime
import base64
import google.protobuf

def node_num_to_id(node_num):
    if node_num is None:
        return None
    if isinstance(node_num, int) is False:
        raise TypeError("node_num_to_id: Integer is required!")
    if node_num == 0xffffffff:
        return "^all"
    return "!"+hex(node_num).replace("0x", "").rjust(8, "0")

def node_id_to_num(node_id):
    if node_id is None:
        return None
    if isinstance(node_id, str) is False:
        raise TypeError("node_id_to_num: String is required!")
    if node_id == "^all":
        return 0xffffffff
    return int(node_id.replace("!", ""), 16)

def get_nodeinfo_by_num(iface, node_num):
    for node_id, node_info in iface.nodes.items():
        # node_id is a string like '!abcdef01' — we convert it to an int
        numeric_id = node_id_to_num(node_id)
        if numeric_id == node_num:
            return node_info
    return None

def get_nodeinfo_by_id(iface, node_id):
    return get_nodeinfo_by_num(iface, node_id_to_num(node_id))

def get_node_names_by_id(iface, node_id):
    node_info = get_nodeinfo_by_id(iface, node_id)
    if node_info is None:
        return None, None
    short_name = node_info["user"]["shortName"] if "user" in node_info and  "shortName" in node_info["user"] else None
    long_name =  node_info["user"]["longName"] if "user" in node_info and "longName" in node_info["user"] else None
    return short_name, long_name

def get_node_names_by_num(iface, node_num):
    return get_node_names_by_id(iface, node_num_to_id(node_num))

def get_iso_date_string(datetime_obj = None):
    dto = datetime_obj if datetime_obj is not None else datetime.datetime.now()
    return dto.replace(microsecond=0).isoformat()+"Z"

def get_iso_date_string_from_timestamp(timestamp = None):
    return get_iso_date_string(datetime.datetime.fromtimestamp(timestamp))

def recursive_msg_to_json(obj, path=""):
    if any([isinstance(obj, typ) for typ in [int, str, float, bool, ]]):
        return obj
    if isinstance(obj, bytes):
        return "base64:"+base64.b64encode(obj).decode("utf-8")
    if isinstance(obj, list):
        new_list = []
        for i, l in enumerate(obj):
            new_list.append(recursive_msg_to_json(l, path=f"{path}.{i}"))
        return new_list
    if isinstance(obj, dict):
        new_obj = {}
        for k, v in obj.items():
            new_obj[k] = recursive_msg_to_json(v, path=f"{path}.{k}")
        return new_obj
    if isinstance(obj, google.protobuf.message.Message):
        new_msg = google.protobuf.json_format.MessageToJson(obj)
        return recursive_msg_to_json(new_msg, path=f"{path}.proto")
    if obj is None:
        return obj
    raise TypeError(f"Unknown Object {path} of type {type(obj)}")

from collections import OrderedDict
class SizeLimitedDict(OrderedDict):
    def __init__(self, maxsize, *args, **kwargs):
        self.maxsize = maxsize
        super().__init__(*args, **kwargs)

    def __setitem__(self, key, value):
        if key in self:
            del self[key]
        elif len(self) >= self.maxsize:
            self.popitem(last=False)   # remove oldest
        super().__setitem__(key, value)

# assert node_num_to_id(0xabf89f8c) == "!abf89f8c"
# assert 0xabf89f8c == node_id_to_num("!abf89f8c")
# assert node_id_to_num(node_num_to_id(node_id_to_num(node_num_to_id(0xabf89f8c)))) == 0xabf89f8c
# assert node_id_to_num(node_num_to_id(node_id_to_num(node_num_to_id(0xf89f8c)))) == 0xf89f8c
