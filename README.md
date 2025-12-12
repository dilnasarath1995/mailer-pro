📘 Mailing Pro – Deployment Guide (Postfix + Python SMTP Capture + Web UI)

Version: Your Current Implementation

This document explains how to deploy the Mailing Pro testing environment on a fresh Ubuntu 24.04 VPS, exactly matching your running version.

✅ 1. Update the VPS
sudo apt update && sudo apt upgrade -y

✅ 2. Install Required Dependencies
sudo apt install -y python3 python3-venv python3-pip postfix mailutils sqlite3 dnsutils

Postfix installer will prompt:

📌 General Mail Configuration Type:

➡️ Select Internet Site

📌 System mail name:

➡️ Use server hostname (example: vmi2962906.contaboserver.net)

✅ 3. Create Application Directories
sudo mkdir -p /opt/fakesmtp
sudo mkdir -p /var/spool/fakesmtp/attachments
sudo chmod -R 777 /var/spool/fakesmtp

✅ 4. Create Python Virtual Environment
cd /opt/fakesmtp
python3 -m venv venv
source venv/bin/activate
pip install flask dnspython aiosmtpd

✅ 5. Install Fake SMTP Capture Server

Create file:

sudo nano /opt/fakesmtp/fakesmtp.py

✅ 6. Install Mailing Pro Web UI

Create file:

sudo nano /opt/fakesmtp/webui.py

Paste the FULL UI CODE you are currently running (Reply-To, SPF/DKIM, History, Delivery Status).

(You already confirmed it's working.)

✅ 7. Create systemd Service for FakeSMTP
sudo nano /etc/systemd/system/fakesmtp.service

Paste:

[Unit]
Description=Fake SMTP Capture Server
After=network.target

[Service]
User=root
ExecStart=/opt/fakesmtp/venv/bin/python /opt/fakesmtp/fakesmtp.py
Restart=always

[Install]
WantedBy=multi-user.target

✅ 8. Create systemd Service for Mailing Pro Web UI
sudo nano /etc/systemd/system/fakesmtp-web.service

Paste:

[Unit]
Description=Mailing Pro Web UI
After=network.target

[Service]
User=root
WorkingDirectory=/opt/fakesmtp
ExecStart=/opt/fakesmtp/venv/bin/python /opt/fakesmtp/webui.py
Restart=always

[Install]
WantedBy=multi-user.target

✅ 9. Start & Enable Services
sudo systemctl daemon-reload
sudo systemctl enable fakesmtp
sudo systemctl enable fakesmtp-web
sudo systemctl start fakesmtp
sudo systemctl start fakesmtp-web

Check:

systemctl status fakesmtp
systemctl status fakesmtp-web

You should see:

active (running)

✅ 10. Open Firewall Ports
sudo ufw allow 25
sudo ufw allow ssh
sudo ufw allow 21
sudo ufw allow 8080
sudo ufw enable

✅ 11. Testing Delivery
📩 Send email using Postfix (real delivery):
echo "Test Body" | mail -s "Test Subject" your@gmail.com

📩 Send spoofed email using Mailing Pro UI:

Open:

http://YOUR_SERVER_IP:8080

Enter:

From Email (spoofable)

To Email

Subject

Message

Your email will:

✔ Be passed to Postfix
✔ Postfix will attempt real internet delivery
✔ Status updated based on:

postqueue -j

/var/log/mail.log

✅ 12. Test SMTP Port
telnet localhost 25

Expect:

220 vmi2962906.contaboserver.net ESMTP Postfix

✅ 13. View Stored Emails (Internal FakeSMTP)

Captured emails stored at:

/var/spool/fakesmtp/\*.eml

Attachments at:

/var/spool/fakesmtp/attachments/

History page:

http://YOUR_SERVER_IP:8080/history

🧪 14. Delivery Status Explanation
Mail Delivered:
status=sent

Deferred:
status=deferred

Failed:
status=bounced

Expired:
removed

Mailing Pro parses this automatically.

🔄 15. Restart Services When Updating Code
sudo systemctl restart fakesmtp
sudo systemctl restart fakesmtp-web

🎉 Deployment Complete

Your current VPS setup is now fully documented:

Feature Status
Postfix real SMTP delivery ✅
Fake SMTP capture ✅
Mailing Pro UI ✅
Reply-To ✅
Attachments ✅
SPF/DKIM/DMARC check ✅
Delivery status tracking ✅
Email history ✅
systemd services ✅
