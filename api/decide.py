
from app import Handler
from redis_engine import RedisEngine


engine = RedisEngine.from_env()


class handler(Handler):
    def do_POST(self):
        if engine is None:
            self.write_json(503, {"error": "STORAGE_NOT_CONFIGURED"})
            return
        self.handle_decision(engine)
