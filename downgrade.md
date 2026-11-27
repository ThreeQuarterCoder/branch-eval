# Boot Disk Downgrade and Data Migration Guide for instance-20260906-124416

### 1. Why GCP Persistent Disks Cannot Be Shrunk Directly or Restored Smaller

- **Block Device Virtualization and File Systems:**

Compute Engine Persistent Disks (PDs) support dynamic online expansion (growing), but Google Cloud does not support shrinking existing disks. Operating system file systems (such as `ext4` or `XFS`) scatter files, metadata blocks, inodes, and journals across the volume's logical block address space. Even if you resize the filesystem inside the OS, the underlying virtualized block layer has no mechanism to safely coalesce and truncate allocated block ranges without risking silent data truncation, superblock destruction, and catastrophic filesystem corruption.

- **Snapshot Restore Constraints:**

Compute Engine snapshots capture point-in-time differential block allocations along with the source volume's disk geometry and partition metadata. When you restore a disk from a snapshot, GCP requires the target disk size to be **equal to or larger than** the snapshot's source disk size ($240\text{ GB}$). A snapshot cannot be restored directly into a smaller $50\text{ GB}$ disk.

- **The Supported Downsizing Strategy:**

To safely downsize, create a clean $50\text{ GB}$ `pd-balanced` boot disk with a fresh operating system image, boot from it, attach the original $240\text{ GB}$ disk as a secondary read-only volume, copy your applications, configurations, and data, and then decommission the old disk.

---

### 2. Step-by-Step Implementation Guide: Downgrading to 50 GB `pd-balanced`

#### Target VM Parameters

- **Instance Name:** `instance-20260906-124416`
- **Zone:** `asia-south1-c`
- **Region:** `asia-south1` (Mumbai)
- **Current Boot Disk:** `instance-20260906-124416` ($240\text{ GB}$ `pd-balanced`)
- **Target Boot Disk:** `instance-boot-50gb` ($50\text{ GB}$ `pd-balanced`)
- **Current Public IP:** `34.47.138.243`

---

#### Critical Pre-Flight Step: Reserve Your Ephemeral Public IP
Your VM currently uses an **ephemeral** external IP address (`34.47.138.243`). If you stop an instance that has an ephemeral IP, Compute Engine releases it back to the regional pool, and the VM receives a new IP upon restart. To preserve `34.47.138.243` for your website, promote it to a static regional IP before stopping the VM:

```bash
gcloud compute addresses create instance-website-ip \
    --project=web-core-506914 \
    --region=asia-south1 \
    --addresses=34.47.138.243
```

---

#### Step 2a: Create a Snapshot Backup of the 240 GB Disk
Create a snapshot of the current disk while it is still running (or shortly before stopping) to ensure you have a recovery point:

```bash
gcloud compute disks snapshot instance-20260906-124416 \
    --project=web-core-506914 \
    --zone=asia-south1-c \
    --snapshot-names=snapshot-instance-240gb-pre-migration \
    --description="Pre-downsize snapshot backup of 240GB boot disk"
```

---

#### Step 2b: Create a Fresh 50 GB `pd-balanced` Disk
Create a new $50\text{ GB}$ `pd-balanced` disk using the Ubuntu 24.04 LTS image family (`ubuntu-2404-lts-amd64`) in `ubuntu-os-cloud`:

```bash
gcloud compute disks create instance-boot-50gb \
    --project=web-core-506914 \
    --zone=asia-south1-c \
    --type=pd-balanced \
    --size=50GB \
    --image-family=ubuntu-2404-lts-amd64 \
    --image-project=ubuntu-os-cloud
```

---

#### Step 2c: Swap and Attach Disks

1. **Protect the 240 GB disk from deletion:**

By default, the boot disk has `autoDelete: true`. Set this to `false` so the disk is never deleted if the VM is modified or deleted:

```bash
   gcloud compute instances set-disk-auto-delete instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c \
       --disk=instance-20260906-124416 \
       --no-auto-delete
```

2. **Stop the VM:**

```bash
   gcloud compute instances stop instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c
```

3. **Detach the original 240 GB boot disk:**

```bash
   gcloud compute instances detach-disk instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c \
       --disk=instance-20260906-124416
```

4. **Attach the new 50 GB disk as the boot disk:**

```bash
   gcloud compute instances attach-disk instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c \
       --disk=instance-boot-50gb \
       --boot \
       --auto-delete
```

5. **Attach the original 240 GB disk as a secondary read-only data disk:**

```bash
   gcloud compute instances attach-disk instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c \
       --disk=instance-20260906-124416 \
       --mode=ro \
       --device-name=old-disk-240gb
```

6. **Start the VM:**

```bash
   gcloud compute instances start instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c
```

---

#### Step 2d: Inside-VM Data and Configuration Migration

1. **SSH into the VM:**

```bash
   gcloud compute ssh instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c
```

2. **Identify and mount the old 240 GB disk partition:**

```bash
   sudo lsblk
```

*The primary boot disk is `sda` (`sda1`), and the secondary 240 GB disk will show as `sdb` (with root partition `sdb1`).*

   Mount the root partition of the old disk as read-only:

```bash
   sudo mkdir -p /mnt/olddisk
   sudo mount -o ro,noload /dev/sdb1 /mnt/olddisk
```

3. **Install necessary runtime packages:**

Update the system and install your web server and runtime dependencies:

```bash
   sudo apt-get update && sudo apt-get install -y nginx python3-pip python3-venv git curl
```

4. **Copy website files and content:**

```bash
   # Web root directories
   if [ -d "/mnt/olddisk/var/www" ]; then
     sudo rsync -avP /mnt/olddisk/var/www/ /var/www/
   fi
```

5. **Copy web server configurations (Nginx / Apache / Caddy):**

```bash
   # Nginx configuration and virtual hosts
   if [ -d "/mnt/olddisk/etc/nginx" ]; then
     sudo cp -rp /mnt/olddisk/etc/nginx/sites-available /etc/nginx/
     sudo cp -rp /mnt/olddisk/etc/nginx/sites-enabled /etc/nginx/
     sudo cp -rp /mnt/olddisk/etc/nginx/conf.d /etc/nginx/ 2>/dev/null || true
     sudo nginx -t
   fi
```

6. **Copy SSL certificates (Let's Encrypt / Certbot):**

```bash
   if [ -d "/mnt/olddisk/etc/letsencrypt" ]; then
     sudo cp -rp /mnt/olddisk/etc/letsencrypt /etc/
   fi
```

7. **Copy agent scripts, OpenRouter keys, and environment configs:**

```bash
   # Copy home directory files, virtualenvs, and .env files
   sudo rsync -avP --exclude='.cache' /mnt/olddisk/home/ /home/

   # Copy application directories if located under /opt or /srv
   if [ -d "/mnt/olddisk/opt" ]; then
     sudo rsync -avP /mnt/olddisk/opt/ /opt/
   fi
   if [ -d "/mnt/olddisk/srv" ]; then
     sudo rsync -avP /mnt/olddisk/srv/ /srv/
   fi
```

8. **Copy custom systemd services and timers:**

```bash
   # Systemd unit files for agent orchestration
   sudo cp -p /mnt/olddisk/etc/systemd/system/*.service /etc/systemd/system/ 2>/dev/null || true
   sudo cp -p /mnt/olddisk/etc/systemd/system/*.timer /etc/systemd/system/ 2>/dev/null || true
   sudo systemctl daemon-reload
```

9. **Copy cron schedules:**

```bash
   # User crontabs and system cron definitions
   if [ -d "/mnt/olddisk/var/spool/cron/crontabs" ]; then
     sudo cp -rp /mnt/olddisk/var/spool/cron/crontabs/* /var/spool/cron/crontabs/ 2>/dev/null || true
   fi
   sudo cp -p /mnt/olddisk/etc/cron.d/* /etc/cron.d/ 2>/dev/null || true
```

10. **Fix file ownership and enable services:**

```bash
    sudo chown -R www-data:www-data /var/www
    sudo systemctl restart nginx
    # Enable and start your specific agent service(s):
    # sudo systemctl enable --now your-agent.service
```

---

#### Step 2e: Test Website and Agent Execution

1. **Verify local HTTP/HTTPS responses:**

```bash
   curl -I http://localhost
   curl -Ik https://localhost
```

2. **Verify public web reachability:**

From your local workstation or external terminal:

```bash
   curl -I http://34.47.138.243
```

3. **Verify agent orchestration and OpenRouter API calls:**
   - Execute a dry run of your agent orchestration script.
   - Confirm that the `OPENROUTER_API_KEY` environment variable is loaded properly.
   - Check service status and application logs:

```bash
     sudo systemctl status your-agent.service
     sudo journalctl -u your-agent.service -n 50 --no-pager
```

4. **Verify disk space on the new 50 GB disk:**

```bash
   df -h /
```

*Ensure that the root partition has ample headroom (typically $40+\text{ GB}$ available).*

---

#### Step 2f: Final Cleanup

Once all services and website endpoints are thoroughly tested and operational:

1. **Unmount the secondary disk inside the VM:**

```bash
   sudo umount /mnt/olddisk
   exit
```

2. **Detach the old 240 GB disk:**

```bash
   gcloud compute instances detach-disk instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c \
       --disk=instance-20260906-124416
```

3. **Delete the old 240 GB disk:**

```bash
   gcloud compute disks delete instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c --quiet
```

*(The snapshot `snapshot-instance-240gb-pre-migration` remains available in Cloud Storage if you ever need an archival recovery copy).*

---

### 3. Monthly Cost Breakdown Comparison (asia-south1)

| Cost Component | Original Monthly Cost (240 GB) | New Monthly Cost (50 GB) | Monthly Savings |
| --- | --- | --- | --- |
| **`e2-small` Compute VM** (730 hrs/mo) | $14.69 | $14.69 | $0.00 |
| **Boot Disk (`pd-balanced`)** | $28.80 ($0.12/GB × 240 GB) | **$6.00** ($0.12/GB × 50 GB) | **-$22.80** |
| **In-Use External Public IP** (730 hrs @ $0.005/hr) | $3.65 | $3.65 | $0.00 |
| **Total Monthly Cost** | **$47.14** | **$24.34** | **-$22.80 (48.4% reduction)** |

By eliminating $190\text{ GB}$ of unneeded persistent block storage allocation, you save **$22.80 every month** (cutting your total VM infrastructure bill nearly in half).

---

### 4. Rollback Instructions

If the new $50\text{ GB}$ OS image encounters missing system libraries, unexpected dependency issues, or configuration errors during migration, you can revert back to the original $240\text{ GB}$ disk in under 2 minutes:

1. **Stop the VM:**

```bash
   gcloud compute instances stop instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c
```

2. **Detach both disks:**

```bash
   gcloud compute instances detach-disk instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c \
       --disk=instance-boot-50gb

   gcloud compute instances detach-disk instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c \
       --disk=instance-20260906-124416
```

3. **Re-attach the original 240 GB disk as the boot disk:**

```bash
   gcloud compute instances attach-disk instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c \
       --disk=instance-20260906-124416 \
       --boot
```

4. **Restart the instance:**

```bash
   gcloud compute instances start instance-20260906-124416 \
       --project=web-core-506914 \
       --zone=asia-south1-c
```

The VM will boot immediately into its original, completely unmodified $240\text{ GB}$ state with all original paths, services, and credentials untouched.
