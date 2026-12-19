# Deploying the demo on an Oracle Cloud Always Free VM

`app.py` is a complete web app: `demo.launch()` starts a server that serves both the page and the backend, so deploying means running that process on a machine with a public IP, keeping it alive, and opening the port. (Serverless hosts like Vercel don't fit: Gradio needs one long-running process.)

## 1. Create the VM
Oracle Cloud console > Compute > Instances > Create. Pick **Ubuntu 22.04/24.04** and an **Ampere A1** shape (the 1 GB AMD micro is too small for chromadb plus the embedding model). Add your SSH public key and note the **public IP**.

## 2. Open the port (two firewalls, both are needed)
**Oracle network**: Networking > your VCN > Security Lists > Default > Add Ingress Rule: source `0.0.0.0/0`, TCP, destination port `7870` (or `80` and `443` if you use Caddy, step 6).

**The VM's own firewall** (Oracle's Ubuntu images block everything except SSH):
```bash
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 7870 -j ACCEPT
sudo netfilter-persistent save
```

## 3. Install
```bash
ssh ubuntu@<public-ip>
sudo apt update && sudo apt install -y python3-venv git
git clone <your-repo-url> knowledge_worker && cd knowledge_worker
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env && nano .env && chmod 600 .env     # add your Groq key and MODEL
python fetch_corpus.py                                                # download the Pydantic docs
```

## 4. Test by hand
```bash
HOST=0.0.0.0 PORT=7870 python app.py
```
The first start downloads the embedding model (about 80 MB) and builds the index from `knowledge-base/`, so give it a minute. Then open `http://<public-ip>:7870`. If it doesn't load, one of the two firewalls in step 2 is the cause.

## 5. Keep it running with systemd
Adjust the user and paths in `deploy/knowledgeworker.service` if yours differ, then:
```bash
sudo cp deploy/knowledgeworker.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now knowledgeworker
journalctl -u knowledgeworker -f        # logs, Ctrl+C to leave
```

## 6. Optional: hostname and HTTPS
1. Get a free subdomain at duckdns.org pointing at your public IP.
2. Open ports 80 and 443 (step 2).
3. Install Caddy (caddyserver.com/docs/install), put your hostname in `deploy/Caddyfile`, copy it to `/etc/caddy/Caddyfile`, and `sudo systemctl restart caddy`.
4. In the service file set `Environment=HOST=127.0.0.1` so only Caddy can reach Gradio, then restart the service.

## Protecting your API quota
Every question a visitor asks costs LLM calls on your key.
- Groq's free tier allows 100 requests per day for the model, and each question uses one to two, so keep `LIMIT_PER_DAY` at 60 or below.
Each visitor gets `LIMIT_PER_IP_HOUR` questions per hour (default 20) and everyone together gets `LIMIT_PER_DAY` per day (default 60). Change them in `.env`.
- Questions are capped at 500 characters and only the last 6 messages of history are sent.
- Errors shown to visitors are generic. Details go to the server log only.
- Behind Caddy the per-visitor limit uses the real client address. If you expose the port directly, a visitor can fake it, but the daily cap still holds.
- Keep `.env` out of git (already in `.gitignore`).

## Updating
```bash
cd ~/knowledge_worker && git pull && sudo systemctl restart knowledgeworker
```

## Running next to another app
Give each app its own `PORT` and its own hostname block in the Caddyfile.

## Notes
- Oracle can reclaim Always Free VMs that stay idle for about 7 days, and it needs a card on file. Keep your repo as the source of truth so you can recreate the VM.
- Render also works: start command `python app.py`, set `HOST=0.0.0.0` (Render provides `PORT`). The free tier sleeps and its disk is ephemeral, which is fine here because the index rebuilds on start.