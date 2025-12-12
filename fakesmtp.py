from aiosmtpd.controller import Controller
from datetime import datetime
import os

STORE_DIR = "/var/spool/fakesmtp"
os.makedirs(STORE_DIR, exist_ok=True)

class MessageHandler:
    async def handle_DATA(self, server, session, envelope):
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        filename = f"{STORE_DIR}/{timestamp}.eml"
        with open(filename, "wb") as f:
            f.write(envelope.original_content or b"")
        print(f"Saved: {filename}")
        return "250 OK"

if __name__ == "__main__":
    controller = Controller(
        handler=MessageHandler(),
        hostname="0.0.0.0",
        port=25   # <--- postfix relay handles delivery, this captures incoming
    )
    controller.start()

    print("Fake SMTP server running on port 25")
    try:
        import time
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        controller.stop()
