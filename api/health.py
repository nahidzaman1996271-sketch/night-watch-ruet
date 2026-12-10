
from app import Handler


class handler(Handler):
    def do_GET(self):
        self.write_json(200, {"status": "ok"})
