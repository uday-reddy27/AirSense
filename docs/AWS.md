# Deploy on AWS EC2 (private demonstration)

This guide is configuration and instructions, not evidence that an AWS deployment has been performed or tested. Costs may apply. Use an AWS account with appropriate permissions, and never place credentials in this repository.

The application runs from `compose.yaml` and reads its credentials from a local `secrets/` directory created by `setup_docker_secrets.py`. There is no `.env` file.

1. **Launch an instance.** Use an Ubuntu 24.04 LTS x86_64 EC2 instance (for example t3.medium, 4 GiB RAM) with about 20-30 GiB of encrypted EBS storage. A smaller instance may run out of memory while building the images. Choose a key pair and a security group that allows SSH (TCP 22) only from your own IP. Do not open ports 5432, 8000 or 8080: the stack publishes the web port on the instance's loopback address only.

2. **Install the tools.** SSH in (`ssh -i path/to/key.pem ubuntu@PUBLIC_IP`), then install Docker Engine and the Compose plugin using the official Ubuntu guide (https://docs.docker.com/engine/install/ubuntu/). Verify with `sudo docker compose version`. Then install the remaining tools:

   ```bash
   sudo apt-get update
   sudo apt-get install -y git python3-venv
   ```

   Ubuntu 24.04 ships Python 3.12, which `setup_docker_secrets.py` requires.

3. **Get the code.**

   ```bash
   git clone https://github.com/uday-reddy27/AirSense.git
   cd AirSense
   ```

4. **Create the credentials.** The setup script must run inside a Python 3.12 virtual environment that has the backend packages installed, because it records their exact versions in `backend/model-constraints.txt`:

   ```bash
   cd backend
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install -r requirements.txt -c model-constraints.txt
   cd ..
   python setup_docker_secrets.py
   ```

   Enter your OpenWeather API key and an operator password of 12 or more characters when prompted. The database passwords are generated automatically. The script never overwrites existing secrets. Keep `secrets/` private and never commit it.

5. **Build and start.**

   ```bash
   sudo docker compose build backend frontend
   sudo docker compose up -d --wait --wait-timeout 300
   sudo docker compose ps
   curl http://127.0.0.1:8080/healthz
   ```

6. **Open the dashboard through an SSH tunnel.** From your own computer:

   ```bash
   ssh -i path/to/key.pem -L 8080:127.0.0.1:8080 ubuntu@PUBLIC_IP
   ```

   With the tunnel connected, open http://localhost:8080 and sign in with the operator password. No inbound web port is required for this private demo.

7. **Public production service (not covered by the steps above).** Put an HTTPS reverse proxy or Application Load Balancer in front, with a domain and TLS certificate. Then update these values in the `x-app-runtime` environment section of `compose.yaml`, because they default to local HTTP only:
   - `AIRSENSE_SECURE_COOKIE` to `"true"` (session cookies must be Secure over HTTPS).
   - `AIRSENSE_ALLOWED_ORIGINS` and `CORS_ORIGINS` to your public `https://` origin.

   Also consider Amazon RDS for PostgreSQL instead of the single database container, and add monitoring, backups, alerting and cost controls. Remember that each forecast request consumes OpenWeather API quota.

8. **Stop and clean up.** Run `sudo docker compose down` when not in use, and stop or terminate the EC2 instance when finished. Check for leftover EBS volumes, Elastic IPs and other billable resources. Back up PostgreSQL before removing the `postgres_data` volume, because deleting it permanently erases the stored forecasts.

References: https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/creating-security-group.html ; https://docs.docker.com/engine/install/ubuntu/
