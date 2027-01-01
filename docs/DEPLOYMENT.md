# Deployment on Alibaba Cloud ECS

GitHub Actions builds the images and the server only downloads them, so a small server is enough.

> **Costs.** Look at the price before you order, and set a spending alert in the billing console. Offers
> change: in December 2026 the student page listed a free server but said that verification of new
> students was closed. Release the server when you no longer need it, because a stopped one can still
> cost money.

## 1. Create the server

In the console: **Elastic Compute Service → Create Instance**.

- Image: Ubuntu 24.04 · 1 to 2 vCPU · 2 GB memory · 40 GB disk · public IP address
- Sign-in: **key pair**, not a password
- Security group, inbound: **80** and **443** from anywhere, **22** for SSH. Nothing else: the database
  and API stay private

GitHub's servers have changing addresses, so automatic deployment needs port 22 open to everyone. That
is acceptable only because passwords are switched off. Deploying by hand? Allow only your own address.

## 2. Install Docker

These are the steps from the [Alibaba Cloud guide](https://www.alibabacloud.com/help/en/ecs/user-guide/install-and-use-docker):

```bash
sudo apt-get update
sudo apt-get -y install ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL http://mirrors.cloud.aliyuncs.com/docker-ce/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] http://mirrors.cloud.aliyuncs.com/docker-ce/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update
sudo apt-get -y install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

Then create a user for deployments:

```bash
sudo adduser --disabled-password --gecos "" deploy
sudo usermod -aG docker deploy          # note: members of this group effectively have root rights
sudo -u deploy mkdir -p -m 700 /home/deploy/.ssh /home/deploy/pulseops
```

## 3. Domain name

Point an `A` record of your domain at the server's public IP address. Caddy then gets the HTTPS
certificate by itself. For a first try without a domain, `1-2-3-4.sslip.io` points to `1.2.3.4`.
For a server in mainland China a domain needs ICP registration, so choose another region.

## 4. Settings on the server

Create `/home/deploy/pulseops/.env` from [.env.example](../.env.example) and protect it:

```bash
chmod 600 .env
```

**Email.** ECS blocks port 25, so use 465. Two options:

| | `SMTP_HOST` | `SMTP_USER` |
|---|---|---|
| Alibaba Cloud Direct Mail, Singapore | `smtpdm-ap-southeast-1.aliyuncs.com` | The sender address from its console |
| Gmail, for a demo | `smtp.gmail.com` | Your address, with an app password |

## 5. First start

Push to `main` and wait until the **images** job is green. On GitHub, open **Packages** and make both
packages public, or run `docker login ghcr.io` on the server. Copy `docker-compose.prod.yml` to the
server, then:

```bash
docker compose -f docker-compose.prod.yml up -d
```

From your computer: `scripts/smoke_test.sh https://your-domain`

Create your account, then set `REGISTRATION_OPEN=false` and run the same command again.

## 6. Automatic deployment

Make a key used only for this, and put the `.pub` part in `/home/deploy/.ssh/authorized_keys`:

```bash
ssh-keygen -t ed25519 -f pulseops_deploy -N ""
```

On GitHub, **Settings → Secrets and variables → Actions**:

| Kind | Name | Value |
|---|---|---|
| Secret | `ECS_HOST` | Public IP address |
| Secret | `ECS_USER` | `deploy` |
| Secret | `ECS_SSH_KEY` | Content of `pulseops_deploy` |
| Secret | `ECS_KNOWN_HOSTS` | Output of `ssh-keyscan -t ed25519 <IP>` |
| Variable | `SITE_ADDRESS` | Your domain |
| Variable | `DEPLOY` | `true` |

From now on a push to `main` is tested, built, deployed and checked. To go back, set `IMAGE_TAG` in
`.env` to an earlier commit and run `up -d`. Database changes are not reversed by that.

## 7. Watch the watcher

- **Cloud Monitor:** install its agent on the server and add alerts for CPU, memory and disk above 80%.
- **From outside:** let another service call `https://your-domain/api/v1/health` and look for
  `"worker":"ok"`. PulseOps cannot report its own failure.

## 8. Backups

```bash
docker compose -f docker-compose.prod.yml exec -T db pg_dump -U pulseops pulseops | gzip > backup.sql.gz
```

Run it every day with cron, copy the file to another place such as OSS, and practise restoring it once.
