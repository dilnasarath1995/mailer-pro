# � Mailing Pro - Deployment Guide

> **A comprehensive email testing environment with SMTP capture, web UI, and delivery tracking**

## 📋 Table of Contents

- [Overview](#overview)
- [System Requirements](#system-requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [Maintenance](#maintenance)

---

## Overview

Mailing Pro is a complete email testing solution that combines:

- **Postfix SMTP Server** - Real email delivery capability
- **Python SMTP Capture Server** - Email interception and storage
- **Web UI** - User-friendly interface with SPF/DKIM validation
- **Delivery Tracking** - Real-time status monitoring

**Target Platform:** Ubuntu 24.04 LTS  
**Deployment Time:** ~15 minutes

---

## System Requirements

### Server Specifications

- **OS:** Ubuntu 24.04 LTS (VPS or dedicated server)
- **RAM:** Minimum 1GB
- **Disk:** Minimum 10GB
- **Network:** Public IP address with ports 25, 8080 accessible

### Required Ports

| Port | Service | Purpose                 |
| ---- | ------- | ----------------------- |
| 25   | SMTP    | Email sending/receiving |
| 8080 | Web UI  | Management interface    |
| 22   | SSH     | Server access           |

---

## Installation

### Step 1: System Update

Update your system packages to the latest versions:

```bash
sudo apt update && sudo apt upgrade -y
```

### Step 2: Install Dependencies

Install all required system packages:

```bash
sudo apt install -y python3 python3-venv python3-pip postfix mailutils sqlite3 dnsutils
```

**Postfix Configuration Prompts:**

1. **General Mail Configuration Type:**  
   → Select `Internet Site`

2. **System mail name:**  
   → Enter your server hostname (e.g., `mail.yourdomain.com` or `vmi2962906.contaboserver.net`)

### Step 3: Create Application Directory Structure

```bash
sudo mkdir -p /opt/fakesmtp
sudo mkdir -p /var/spool/fakesmtp/attachments
sudo chmod -R 777 /var/spool/fakesmtp
```

### Step 4: Setup Python Virtual Environment

```bash
cd /opt/fakesmtp
python3 -m venv venv
source venv/bin/activate
pip install flask dnspython aiosmtpd
```

### Step 5: Deploy Application Files

Copy your application files to the deployment directory:

```bash
sudo nano /opt/fakesmtp/fakesmtp.py
```

_Paste the contents of your `fakesmtp.py` file_

```bash
sudo nano /opt/fakesmtp/webui.py
```

_Paste the contents of your `webui.py` file (with Reply-To, SPF/DKIM, History, and Delivery Status features)_

---

## Configuration

### Step 6: Configure systemd Services

#### Create FakeSMTP Service

```bash
sudo nano /etc/systemd/system/fakesmtp.service
```

Add the following configuration:

```ini
[Unit]
Description=Fake SMTP Capture Server
After=network.target

[Service]
User=root
ExecStart=/opt/fakesmtp/venv/bin/python /opt/fakesmtp/fakesmtp.py
Restart=always

[Install]
WantedBy=multi-user.target
```

#### Create Web UI Service

```bash
sudo nano /etc/systemd/system/fakesmtp-web.service
```

Add the following configuration:

```ini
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
```

### Step 7: Enable and Start Services

```bash
sudo systemctl daemon-reload
sudo systemctl enable fakesmtp
sudo systemctl enable fakesmtp-web
sudo systemctl start fakesmtp
sudo systemctl start fakesmtp-web
```

**Verify Services are Running:**

```bash
systemctl status fakesmtp
systemctl status fakesmtp-web
```

Expected output: `active (running)` in green

### Step 8: Configure Firewall

Open required ports using UFW:

```bash
sudo ufw allow 25
sudo ufw allow 8080
sudo ufw allow 22
sudo ufw enable
```

---

## Testing

### Test SMTP Connectivity

Verify that the SMTP server is accessible:

```bash
telnet localhost 25
```

**Expected Response:**

```
220 vmi2962906.contaboserver.net ESMTP Postfix
```

Press `Ctrl+]` then type `quit` to exit telnet.

### Send Test Email via Command Line

Test Postfix email delivery:

```bash
echo "Test email body" | mail -s "Test Subject" your@gmail.com
```

### Access Web Interface

Open your browser and navigate to:

```
http://YOUR_SERVER_IP:8080
```

**Web UI Features:**

- ✉️ **Send Email** - Compose and send emails with customizable headers
- 📊 **Email History** - View all captured emails
- 🔍 **SPF/DKIM Validation** - Automatic DNS record checking
- 📈 **Delivery Tracking** - Real-time delivery status updates
- 📎 **Attachment Support** - Send and receive file attachments

### Send Email via Web UI

1. Navigate to `http://YOUR_SERVER_IP:8080`
2. Fill in the form:
   - **From Email** (spoofable for testing)
   - **To Email**
   - **Subject**
   - **Message**
   - **Reply-To** (optional)
3. Click **Send Email**

**Email Processing Flow:**

1. ✅ Email captured by FakeSMTP server
2. ✅ Forwarded to Postfix for real delivery
3. ✅ Delivery status tracked via `postqueue` and `/var/log/mail.log`
4. ✅ Status displayed in Web UI

### View Email History

Access the history page to see all captured emails:

```
http://YOUR_SERVER_IP:8080/history
```

**Stored Email Locations:**

- **Email Files:** `/var/spool/fakesmtp/*.eml`
- **Attachments:** `/var/spool/fakesmtp/attachments/`

---

## Troubleshooting

### Check Service Status

```bash
systemctl status fakesmtp
systemctl status fakesmtp-web
```

### View Service Logs

**FakeSMTP Logs:**

```bash
sudo journalctl -u fakesmtp -f
```

**Web UI Logs:**

```bash
sudo journalctl -u fakesmtp-web -f
```

**Postfix Mail Logs:**

```bash
sudo tail -f /var/log/mail.log
```

### Check Postfix Queue

View emails waiting in queue:

```bash
postqueue -p
```

View queue in JSON format:

```bash
postqueue -j
```

### Delivery Status Reference

| Status     | Description            | Meaning                   |
| ---------- | ---------------------- | ------------------------- |
| `sent`     | Successfully delivered | Email reached destination |
| `deferred` | Temporary failure      | Retry scheduled           |
| `bounced`  | Permanent failure      | Delivery impossible       |
| `removed`  | Expired from queue     | Too many retry attempts   |

### Common Issues

**Port 25 is blocked:**

- Contact your hosting provider to unblock SMTP port
- Some providers (AWS, Google Cloud) block port 25 by default

**Service won't start:**

```bash
# Check Python path is correct
/opt/fakesmtp/venv/bin/python --version

# Verify file permissions
ls -la /opt/fakesmtp/
```

**Emails not being captured:**

```bash
# Check FakeSMTP is listening
netstat -tulpn | grep 2525

# Verify directory permissions
ls -la /var/spool/fakesmtp/
```

---

## Maintenance

### Restart Services

After updating code or configuration:

```bash
sudo systemctl restart fakesmtp
sudo systemctl restart fakesmtp-web
```

### Stop Services

```bash
sudo systemctl stop fakesmtp
sudo systemctl stop fakesmtp-web
```

### Update Application Code

1. Edit the Python files:

   ```bash
   sudo nano /opt/fakesmtp/fakesmtp.py
   sudo nano /opt/fakesmtp/webui.py
   ```

2. Restart services:
   ```bash
   sudo systemctl restart fakesmtp fakesmtp-web
   ```

### Clean Email Storage

Remove old captured emails:

```bash
sudo rm -f /var/spool/fakesmtp/*.eml
sudo rm -rf /var/spool/fakesmtp/attachments/*
```

### Backup Configuration

```bash
# Backup application files
sudo tar -czf mailing-pro-backup.tar.gz /opt/fakesmtp /etc/systemd/system/fakesmtp*.service

# Backup emails
sudo tar -czf emails-backup.tar.gz /var/spool/fakesmtp
```

---

## 🎉 Deployment Complete!

Your Mailing Pro installation is now ready for use. Access the web interface at:

```
http://YOUR_SERVER_IP:8080
```

### Quick Reference

| Component     | Location               | Command                       |
| ------------- | ---------------------- | ----------------------------- |
| Application   | `/opt/fakesmtp/`       | `cd /opt/fakesmtp`            |
| Email Storage | `/var/spool/fakesmtp/` | `ls -la /var/spool/fakesmtp/` |
| Service Logs  | SystemD Journal        | `journalctl -u fakesmtp`      |
| Mail Logs     | `/var/log/mail.log`    | `tail -f /var/log/mail.log`   |

### Support

For issues or questions, check:

- Service logs via `journalctl`
- Postfix logs in `/var/log/mail.log`
- Email queue status with `postqueue -p`

---

**Version:** 1.0  
**Last Updated:** December 2025  
**Platform:** Ubuntu 24.04 LTS
