# Deploy on AWS EC2 (private demonstration)

This guide is configuration/instructions, not evidence that an AWS deployment has been performed. Costs may apply. Use an AWS account with appropriate permissions; do not place credentials in this repository.

1. Launch an Ubuntu 24.04 LTS x86_64 EC2 instance (e.g., t3.medium, 4 GiB RAM) with around 20–30 GiB encrypted EBS. A smaller instance might have insufficient memory for builds. Select a key pair and a security group allowing SSH (TCP 22) only from your own IP. Do not open ports 5432 or 8000. Keep the application on loopback for the initial demo.
2. SSH in from PowerShell or your shell (`ssh -i path/to/key.pem ubuntu@PUBLIC_IP`). Install Docker Engine and the Compose plugin via the official Ubuntu guide: https://docs.docker.com/engine/install/ubuntu/. Verify `sudo docker compose version`.
3. Upload your extracted folder or ZIP using `scp` from your machine. Example: `scp -i path/to/key.pem air-quality-system.zip ubuntu@PUBLIC_IP:~/`. On EC2 install unzip (`sudo apt-get update && sudo apt-get install -y unzip`), unzip and enter the extracted project directory.
4. Copy `.env.example` to `.env`. Set a strong URL-safe random alphanumeric PostgreSQL password (e.g. generate with `openssl rand -hex 24`), `BIND_ADDRESS=127.0.0.1`, and optionally live API credentials. Restrict the file (`chmod 600 .env`). Do not commit secrets. On a pre-existing PostgreSQL volume, changing POSTGRES_PASSWORD in .env does not change the database user's existing password.
5. Run `sudo docker compose up --build -d` and `sudo docker compose ps`. Verify on EC2: `curl http://127.0.0.1:8080/api/health`.
6. From your computer, establish an SSH tunnel: `ssh -i path/to/key.pem -L 8080:127.0.0.1:8080 ubuntu@PUBLIC_IP`. With the tunnel connected open http://localhost:8080. No inbound web port is required for this private demo.
7. For a public production service, place an authenticated HTTPS reverse proxy or Application Load Balancer in front, configure a domain and TLS, apply access restrictions/rate limits, and consider RDS PostgreSQL instead of a single-container database. Add monitoring, backups, alerting, migrations, and cost controls. Do not publicly expose the unauthenticated demo write endpoints; OpenWeather requests can consume API quota. If using RDS, update DATABASE_URL via a secure secret injection mechanism and configure network access only from the backend.
8. Stop containers when not needed (`sudo docker compose down`), and stop or terminate EC2 when finished. Check for remaining EBS volumes, IPs and other billable resources. Back up PostgreSQL before removing the volume.

References: https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/creating-security-group.html ; https://docs.docker.com/engine/install/ubuntu/ .
