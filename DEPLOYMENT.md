# Deployment Guide

These steps put the app on a Linux virtual machine in the cloud and make it
reachable at `http://<public-ip>`.

## 1. Get a server

### Option A – Azure for Students (no credit card, $100 credit)
1. Sign up at https://azure.microsoft.com/free/students with your university e-mail.
2. Portal → **Virtual machines → Create → Azure virtual machine**
   - Image: **Ubuntu Server 24.04 LTS**
   - Size: **Standard_B1s** or **B2s** (1–2 vCPU, 1–4 GB RAM is enough)
   - Authentication: **SSH public key** (download the `.pem` key) and username `azureuser`
   - Inbound ports: allow **SSH (22)** and **HTTP (80)**
3. Click **Create**. When it is ready, copy the **Public IP address** from the VM overview page.

### Option B – Oracle Cloud Free Tier (always free)
1. Sign up at https://www.oracle.com/cloud/free/
2. **Compute → Instances → Create instance**, choose image **Canonical Ubuntu 22.04/24.04**
   and shape **VM.Standard.E2.1.Micro** or **VM.Standard.A1.Flex** (Ampere, free).
   Save the SSH private key.
3. Open port 80: **Networking → Virtual Cloud Networks → (your VCN) → Security Lists → Default →
   Add Ingress Rule**: Source CIDR `0.0.0.0/0`, IP Protocol TCP, Destination port `80`.
4. Copy the instance's **Public IP address**.

(AWS EC2 works the same way: create an Ubuntu `t2.micro`/`t3.micro` instance and,
in its *Security Group*, allow inbound TCP 22 and 80.)

## 2. Connect with SSH

```bash
chmod 400 mykey.pem
ssh -i mykey.pem azureuser@<public-ip>      # Oracle: ubuntu@<public-ip>
```

## 3. Set up the server and start the app

Run on the server:

```bash
curl -fsSL https://raw.githubusercontent.com/GITHUB_USER/REPO_NAME/main/deploy/setup-server.sh -o setup.sh
bash setup.sh https://github.com/GITHUB_USER/REPO_NAME.git
```

The script:
1. installs Docker Engine, the Compose plugin and git
2. clones the repository
3. creates a `.env` file with a random database password and secret key
4. opens port 80 in the OS firewall (ufw / Oracle iptables)
5. runs `docker compose up -d --build`

Manual equivalent:

```bash
sudo apt-get update && sudo apt-get install -y git
curl -fsSL https://get.docker.com | sudo sh
git clone https://github.com/GITHUB_USER/REPO_NAME.git && cd REPO_NAME
sudo docker compose up -d --build
```

## 4. Check it from the internet

Open `http://<public-ip>` in a browser and log in with `admin / admin123`.

If the page does not open:

| Check | Command / place |
|---|---|
| Are the containers running? | `sudo docker compose ps` |
| App logs | `sudo docker compose logs web` |
| Does it answer on the server itself? | `curl -I http://localhost` |
| Cloud firewall | Azure: VM → Networking → inbound rule for port 80 · Oracle: Security List ingress rule · AWS: Security Group |
| OS firewall | `sudo ufw status` · Oracle: `sudo iptables -L INPUT -n` |

## Updating the app on the server

```bash
cd REPO_NAME
git pull
sudo docker compose up -d --build
```

Security notes: the database port (5432) is **not** published to the internet; only
the web app on port 80 is. The `.env` file with the real secrets is not committed to git.
