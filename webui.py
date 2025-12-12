#!/usr/bin/env python3
"""
/opt/fakesmtp/webui.py

Mailing Pro — Flask Web UI with history and Postfix delivery status.

Requirements:
  pip install flask dnspython werkzeug

Notes:
- Writes .eml files to /var/spool/fakesmtp
- Uses SQLite DB at /var/spool/fakesmtp/messages.db
- Uses postqueue -j and /var/log/mail.log to infer delivery status (Postfix must be installed)
- Service should run as a user that can read /var/log/mail.log (or grant sudo for grep/postqueue if needed)
"""

from flask import Flask, request, render_template_string, send_file, redirect, url_for, flash
import os, time, uuid, sqlite3, subprocess, json, smtplib
import dns.resolver
from werkzeug.utils import secure_filename
from email.header import Header

# ---------------- CONFIG ----------------
APP_HOST = "0.0.0.0"
APP_PORT = 8080

STORE_DIR = "/var/spool/fakesmtp"
ATTACH_DIR = os.path.join(STORE_DIR, "attachments")
DB_PATH = os.path.join(STORE_DIR, "messages.db")

SMTP_HOST = "localhost"
SMTP_PORT = 25

SEND_RETRY_COUNT = 2
SEND_RETRY_DELAY = 1  # seconds
# ----------------------------------------

os.makedirs(STORE_DIR, exist_ok=True)
os.makedirs(ATTACH_DIR, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.urandom(24)

# ----------------- SQLite helpers -----------------
def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        test_id TEXT UNIQUE,
        filename TEXT,
        from_addr TEXT,
        to_addr TEXT,
        subject TEXT,
        ctype TEXT,
        timestamp INTEGER
    )
    """)
    conn.commit()
    conn.close()

def insert_meta(test_id, filename, from_addr, to_addr, subject, ctype):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("INSERT OR IGNORE INTO messages (test_id, filename, from_addr, to_addr, subject, ctype, timestamp) VALUES (?,?,?,?,?,?,?)",
                (test_id, filename, from_addr, to_addr, subject, ctype, int(time.time())))
    conn.commit()
    conn.close()

def list_meta():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT test_id, filename, from_addr, to_addr, subject, ctype, timestamp FROM messages ORDER BY timestamp DESC")
    rows = cur.fetchall()
    conn.close()
    return rows

def delete_meta_by_filename(filename):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("DELETE FROM messages WHERE filename=?", (filename,))
    conn.commit()
    conn.close()

init_db()

# ----------------- DNS check -----------------
def dns_check(domain, record_type):
    try:
        answers = dns.resolver.resolve(domain, record_type)
        raw = "\n".join([str(r) for r in answers])
        if len(raw) > 500:
            return raw[:500] + "\n[TRUNCATED]"
        return raw
    except Exception:
        return "Not Found"

# ----------------- Postfix status helpers -----------------
def postqueue_json():
    """
    Try to run postqueue -j and return parsed JSON list (or None).
    If system requires sudo, you may need to adjust service user privileges.
    """
    try:
        proc = subprocess.run(["postqueue", "-j"], capture_output=True, text=True, timeout=6)
        out = proc.stdout.strip()
        if not out:
            return None
        try:
            data = json.loads(out)
            return data
        except json.JSONDecodeError:
            # Some systems print newline-separated JSON objects; try to coerce
            lines = [l for l in out.splitlines() if l.strip()]
            items = []
            for ln in lines:
                try:
                    items.append(json.loads(ln))
                except:
                    continue
            return items if items else None
    except Exception:
        return None

def find_queue_entry_by_testid(test_id):
    """
    Search postqueue JSON entries for the test_id text.
    Returns queue_name or None and entry dict if found.
    """
    data = postqueue_json()
    if not data:
        return None, None
    for entry in data:
        try:
            text = json.dumps(entry)
            if test_id in text:
                return entry.get("queue_name", None), entry
        except:
            continue
    return None, None

def parse_maillog_for_testid(test_id, lines=5000):
    """
    Grep /var/log/mail.log for the test_id. Returns last matched line(s).
    Requires the running user to have read access to mail.log (root usually).
    """
    logfile = "/var/log/mail.log"
    if not os.path.exists(logfile):
        return None
    try:
        # read tail portion to limit scanning
        with open(logfile, "r", errors="ignore") as fh:
            fh.seek(0, os.SEEK_END)
            end = fh.tell()
            size = min(end, 2000000)  # last 2MB
            fh.seek(max(0, end - size))
            tail = fh.read()
        # search for lines containing test_id
        matches = [l for l in tail.splitlines() if test_id in l]
        return matches
    except Exception:
        return None

def infer_delivery_status(test_id):
    """
    Returns human friendly status:
    - Delivered
    - Deferred
    - Queued (active)
    - Held
    - Bounced / Rejected
    - Not found (likely delivered/removed from queue)
    - Unknown / Error
    """
    try:
        qname, entry = find_queue_entry_by_testid(test_id)
        if qname:
            qn = qname.lower()
            if "active" in qn:
                return "Processing (active)"
            if "deferred" in qn:
                return "Deferred (greylisted / tempfail)"
            if "hold" in qn:
                return "Held in queue"
            return f"In Queue ({qn})"
        # not in postqueue JSON - check mail.log for status lines mentioning a queue id and status=
        lines = parse_maillog_for_testid(test_id)
        if lines:
            # examine last lines for status=
            last = lines[-1].lower()
            if "status=sent" in last or "status=completed" in last or "status=ok" in last:
                return "Delivered"
            if "status=deferred" in last or "deferred" in last:
                return "Deferred (greylisted / tempfail)"
            if "status=bounced" in last or "bounce" in last:
                return "Bounced / Rejected"
            # other clues
            if "removed" in last and "from queue" in last:
                return "Delivered (removed from queue)"
            return "Queued / In logs"
        # no data
        return "Not found in queue (may be delivered or expired)"
    except Exception as e:
        return f"Unknown (error: {e})"

# ----------------- send helper (double send) -----------------
def send_with_retries(from_addr, to_addr, message, retries=SEND_RETRY_COUNT):
    last_exc = None
    ok = False
    for i in range(retries):
        try:
            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as smtp:
                smtp.sendmail(from_addr, [to_addr], message)
            ok = True
        except Exception as e:
            last_exc = e
        time.sleep(SEND_RETRY_DELAY)
    return ok, last_exc

# ----------------- Templates -----------------
MAIN_HTML = """<!doctype html>
<html>
<head>
<title>Mailing Pro – QA</title>
<link href="https://cdn.jsdelivr.net/npm/tailwindcss@2.2.19/dist/tailwind.min.css" rel="stylesheet">
</head>
<body class="bg-gray-100 text-gray-800">
<div class="max-w-3xl mx-auto mt-10 bg-white p-8 shadow-lg rounded-lg">
<h2 class="text-3xl font-bold mb-4 text-center">Mailing Pro</h2>

<form method="POST" enctype="multipart/form-data" class="space-y-4">
  <div><label class="font-semibold">From Name:</label><input name="from_name" class="w-full border p-2 rounded"></div>
  <div><label class="font-semibold">From Email:</label><input name="from_email" type="email" class="w-full border p-2 rounded" required></div>
  <div><label class="font-semibold">Reply-To Name:</label><input name="reply_name" class="w-full border p-2 rounded"></div>
  <div><label class="font-semibold">Reply-To Email:</label><input name="reply_email" type="email" class="w-full border p-2 rounded"></div>
  <div><label class="font-semibold">To Email:</label><input name="to_email" type="email" class="w-full border p-2 rounded" required></div>
  <div><label class="font-semibold">Subject:</label><input name="subject" class="w-full border p-2 rounded"></div>
  <div><label class="font-semibold">Attachment:</label><input name="file" type="file" class="w-full border p-2 rounded"></div>
  <div>
    <label class="font-semibold">Content Type:</label><br>
    <input type="radio" name="ctype" value="text/plain" checked> Text
    <input type="radio" name="ctype" value="text/html"> HTML
  </div>
  <div><label class="font-semibold">Message:</label><textarea name="message" class="w-full border p-2 rounded" rows="8"></textarea></div>
  <div><label class="font-semibold">Captcha: Type 1234</label><input name="captcha" class="w-full border p-2 rounded" required></div>
  <div class="flex space-x-2">
    <button class="w-full bg-blue-600 hover:bg-blue-700 text-white p-3 rounded">Send Email</button>
  </div>
</form>

<div class="mt-6 flex justify-between">
  <div class="text-sm text-gray-500">© Mailing Pro</div>
</div>

{% if result %}
<hr class="my-6">
<h3 class="text-xl font-bold mb-2">Result</h3>
<div class="p-3 border rounded bg-green-50">
  <b>File:</b> {{ filename }}<br>
  <b>Test ID:</b> {{ test_id }}<br>
  <b>Send status:</b> {{ send_status }}<br>
  <b>Delivery status:</b> {{ delivery_status }}
</div>

<div class="mt-4">
  <h4 class="font-semibold">SPF / DKIM / DMARC for {{ domain }}</h4>
  <div class="p-3 rounded {{ 'bg-green-100' if 'v=spf1' in result['spf'] else 'bg-red-100' }}"><b>SPF:</b><pre>{{ result['spf'] }}</pre></div>
  <div class="p-3 rounded {{ 'bg-green-100' if 'v=DKIM1' in result['dkim'] else 'bg-red-100' }}"><b>DKIM:</b><pre>{{ result['dkim'] }}</pre></div>
  <div class="p-3 rounded {{ 'bg-green-100' if 'v=DMARC1' in result['dmarc'] else 'bg-red-100' }}"><b>DMARC:</b><pre>{{ result['dmarc'] }}</pre></div>
</div>
{% endif %}

</div>
</body>
</html>
"""

HISTORY_HTML = """<!doctype html>
<html>
<head>
<title>Mailing Pro – History</title>
<link href="https://cdn.jsdelivr.net/npm/tailwindcss@2.2.19/dist/tailwind.min.css" rel="stylesheet">
</head>
<body class="bg-gray-100 text-gray-800">
<div class="max-w-6xl mx-auto mt-8 bg-white p-6 shadow-lg rounded-lg">
<h2 class="text-2xl font-bold mb-4">Message History</h2>
<a href="/" class="text-blue-600 underline">← Back</a>
<table class="w-full mt-4 table-auto border-collapse">
<thead>
<tr class="bg-gray-200">
  <th class="p-2 border">Time</th>
  <th class="p-2 border">From</th>
  <th class="p-2 border">To</th>
  <th class="p-2 border">Subject</th>
  <th class="p-2 border">File</th>
  <th class="p-2 border">Status</th>
  <th class="p-2 border">Actions</th>
</tr>
</thead>
<tbody>
{% for r in rows %}
<tr>
  <td class="p-2 border text-sm">{{ r.time }}</td>
  <td class="p-2 border text-sm">{{ r.from_addr }}</td>
  <td class="p-2 border text-sm">{{ r.to_addr }}</td>
  <td class="p-2 border text-sm">{{ r.subject }}</td>
  <td class="p-2 border text-sm">{{ r.filename }}</td>
  <td class="p-2 border text-sm">{{ r.status }}</td>
  <td class="p-2 border text-sm">
    <a class="text-blue-600 underline" href="/view/{{ r.filename }}">View</a> |
    <a class="text-green-600 underline" href="/download/{{ r.filename }}">Download</a> |
    <a class="text-red-600 underline" href="/delete/{{ r.filename }}">Delete</a>
  </td>
</tr>
{% endfor %}
</tbody>
</table>
<p class="text-sm text-gray-500 mt-3">Status is polled from Postfix (postqueue -j and mail.log). "Not found" typically means delivered or removed from queue.</p>
</div>
</body>
</html>
"""

VIEW_HTML = """<!doctype html>
<html>
<head>
<title>View Message</title>
<link href="https://cdn.jsdelivr.net/npm/tailwindcss@2.2.19/dist/tailwind.min.css" rel="stylesheet">
</head>
<body class="bg-gray-100 text-gray-800">
<div class="max-w-4xl mx-auto mt-8 bg-white p-6 shadow-lg rounded-lg">
<a href="/history" class="text-blue-600 underline">← Back</a>
<h2 class="text-2xl font-bold mb-4">Message Content</h2>
<pre class="bg-gray-50 p-4 rounded whitespace-pre-wrap text-sm">{{ content }}</pre>
</div>
</body>
</html>
"""

# ----------------- Routes -----------------
@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        # simple captcha
        if request.form.get("captcha", "") != "1234":
            return "Invalid captcha", 400

        from_name = request.form.get("from_name", "").strip()
        from_email = request.form.get("from_email", "").strip()
        reply_name = request.form.get("reply_name", "").strip()
        reply_email = request.form.get("reply_email", "").strip()
        to_email = request.form.get("to_email", "").strip()
        subject = request.form.get("subject", "").strip()
        ctype = request.form.get("ctype", "text/plain")
        msg_body = request.form.get("message", "")

        fullname = f"{from_name} <{from_email}>" if from_name else from_email

        # Test ID
        test_id = str(uuid.uuid4())

        # Reply-To header
        reply_hdr = ""
        if reply_email:
            if reply_name:
                reply_hdr = f"Reply-To: {reply_name} <{reply_email}>\r\n"
            else:
                reply_hdr = f"Reply-To: {reply_email}\r\n"

        # Build message with X-Test-ID
        headers = [
            f"From: {fullname}",
            f"To: {to_email}",
            f"Subject: {Header(subject, 'utf-8')}",
            f"X-Test-ID: {test_id}",
        ]
        if reply_hdr:
            headers.append(reply_hdr.strip())
        headers.extend([
            "MIME-Version: 1.0",
            f"Content-Type: {ctype}; charset=utf-8",
            "",
        ])
        message = "\r\n".join(headers) + msg_body

        # save attachment (if present)
        file = request.files.get("file")
        if file and file.filename:
            safe = secure_filename(file.filename)
            dest = os.path.join(ATTACH_DIR, f"{int(time.time())}_{safe}")
            file.save(dest)

        # store .eml
        ts = time.strftime("%Y%m%d-%H%M%S")
        filename = f"{ts}-{test_id}.eml"
        path = os.path.join(STORE_DIR, filename)
        with open(path, "wb") as fh:
            fh.write(message.encode("utf-8", errors="replace"))

        # store metadata
        insert_meta(test_id, filename, from_email, to_email, subject, ctype)

        # send with retries
        ok, exc = send_with_retries(from_email, to_email, message)

        # check delivery status
        delivery_status = infer_delivery_status(test_id)

        domain = from_email.split("@")[-1] if "@" in from_email else ""
        result = {
            "spf": dns_check(domain, "TXT") if domain else "N/A",
            "dkim": dns_check(f"default._domainkey.{domain}", "TXT") if domain else "N/A",
            "dmarc": dns_check(f"_dmarc.{domain}", "TXT") if domain else "N/A",
        }
        send_status = "OK" if ok else f"Failed: {exc}"

        return render_template_string(MAIN_HTML, result=result, filename=filename, test_id=test_id, send_status=send_status, delivery_status=delivery_status, domain=domain)

    return render_template_string(MAIN_HTML)

@app.route("/history")
def history():
    rows = []
    for (test_id, filename, from_addr, to_addr, subject, ctype, ts) in list_meta():
        human = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))
        status = infer_delivery_status(test_id)
        rows.append({
            "test_id": test_id,
            "filename": filename,
            "from_addr": from_addr,
            "to_addr": to_addr,
            "subject": subject,
            "ctype": ctype,
            "time": human,
            "status": status
        })
    return render_template_string(HISTORY_HTML, rows=rows)

@app.route("/view/<path:filename>")
def view(filename):
    path = os.path.join(STORE_DIR, filename)
    if not os.path.exists(path):
        return "File not found", 404
    with open(path, "r", errors="ignore") as fh:
        content = fh.read()
    return render_template_string(VIEW_HTML, content=content)

@app.route("/download/<path:filename>")
def download(filename):
    path = os.path.join(STORE_DIR, filename)
    if not os.path.exists(path):
        return "File not found", 404
    return send_file(path, as_attachment=True)

@app.route("/delete/<path:filename>")
def delete(filename):
    path = os.path.join(STORE_DIR, filename)
    if os.path.exists(path):
        try:
            os.remove(path)
        except Exception as e:
            return f"Could not delete: {e}", 500
    delete_meta_by_filename(filename)
    return redirect(url_for("history"))

# ----------------- Run -----------------
if __name__ == "__main__":
    app.run(host=APP_HOST, port=APP_PORT)