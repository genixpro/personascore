terraform {
  required_providers {
    google = { source = "hashicorp/google", version = "~> 7.0" }
  }
}

variable "project" { type = string }
variable "region" { type = string }
variable "browser_origin" { type = string }
variable "quarantine_bucket" { type = string }
variable "signature_bucket" { type = string }
variable "api_account" { type = string }
variable "worker_account" { type = string }
variable "renderer_image" {
  type = string
  validation {
    condition     = can(regex("@sha256:[0-9a-f]{64}$", var.renderer_image))
    error_message = "Use the verified document-renderer image digest."
  }
}
variable "worker_image" {
  type = string
  validation {
    condition     = can(regex("@sha256:[0-9a-f]{64}$", var.worker_image))
    error_message = "Use the verified worker image digest."
  }
}
variable "worker_environment" {
  description = "Non-secret worker configuration, including queue, job and dispatch identity."
  type        = map(string)
}
variable "mongodb_secret" { type = string }
variable "worker_network" { type = string }
variable "worker_subnetwork" { type = string }
variable "renderer_cidr" { type = string }

locals {
  office = "docker.io/gotenberg/gotenberg@sha256:53073e798c8ef39ea2187e44cb67bab77894ea2509100b94c4fe3b461f7b2996"
  clam   = "docker.io/clamav/clamav@sha256:cc5dfc094ba3afcec914ce00a860e9263d24ac6625131fc69c943cdd2bae5f56"
}

resource "google_storage_bucket" "quarantine" {
  project                     = var.project
  name                        = var.quarantine_bucket
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  cors {
    origin          = [var.browser_origin]
    method          = ["PUT"]
    response_header = ["Content-Type", "Range"]
    max_age_seconds = 600
  }
  lifecycle_rule {
    condition { age = 1 }
    action { type = "Delete" }
  }
  soft_delete_policy { retention_duration_seconds = 0 }
}
resource "google_storage_bucket" "signatures" {
  project                     = var.project
  name                        = var.signature_bucket
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
}
resource "google_service_account" "renderer" {
  project    = var.project
  account_id = "ps-document-renderer"
}
resource "google_service_account" "updater" {
  project    = var.project
  account_id = "ps-av-updater"
}
resource "google_service_account" "events" {
  project    = var.project
  account_id = "ps-document-event-delivery"
}
resource "google_storage_bucket_iam_member" "api" {
  for_each = toset(["roles/storage.objectCreator", "roles/storage.objectViewer"])
  bucket   = google_storage_bucket.quarantine.name
  role     = each.value
  member   = "serviceAccount:${var.api_account}"
}
resource "google_storage_bucket_iam_member" "worker" {
  bucket = google_storage_bucket.quarantine.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${var.worker_account}"
}
resource "google_storage_bucket_iam_member" "scanner" {
  bucket = google_storage_bucket.signatures.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.renderer.email}"
}
resource "google_storage_bucket_iam_member" "updater" {
  bucket = google_storage_bucket.signatures.name
  role   = "roles/storage.objectUser"
  member = "serviceAccount:${google_service_account.updater.email}"
}

# No peering, default route or Cloud NAT. Private Google Access is reserved for the signature volume.
resource "google_compute_network" "render" {
  project                         = var.project
  name                            = "ps-document-isolation"
  auto_create_subnetworks         = false
  delete_default_routes_on_create = true
}
resource "google_compute_subnetwork" "render" {
  project                  = var.project
  name                     = "ps-document-isolation"
  network                  = google_compute_network.render.id
  region                   = var.region
  ip_cidr_range            = var.renderer_cidr
  private_ip_google_access = true
}
resource "google_compute_firewall" "deny" {
  project            = var.project
  name               = "ps-document-deny-egress"
  network            = google_compute_network.render.name
  direction          = "EGRESS"
  priority           = 1000
  destination_ranges = ["0.0.0.0/0"]
  deny { protocol = "all" }
}
# The scanner uses the GCS volume's restricted Google APIs path.
resource "google_compute_route" "apis" {
  project          = var.project
  name             = "ps-document-restricted-apis"
  network          = google_compute_network.render.id
  dest_range       = "199.36.153.4/30"
  next_hop_gateway = "default-internet-gateway"
}
resource "google_compute_firewall" "apis" {
  project            = var.project
  name               = "ps-document-signature-read"
  network            = google_compute_network.render.name
  direction          = "EGRESS"
  priority           = 900
  destination_ranges = ["199.36.153.4/30"]
  allow {
    protocol = "tcp"
    ports    = ["443"]
  }
}
resource "google_dns_managed_zone" "apis" {
  project    = var.project
  name       = "ps-document-private-apis"
  dns_name   = "googleapis.com."
  visibility = "private"
  private_visibility_config {
    networks { network_url = google_compute_network.render.id }
  }
}
resource "google_dns_record_set" "apis" {
  project      = var.project
  name         = "*.googleapis.com."
  type         = "A"
  ttl          = 300
  managed_zone = google_dns_managed_zone.apis.name
  rrdatas      = ["199.36.153.4", "199.36.153.5", "199.36.153.6", "199.36.153.7"]
}

resource "google_cloud_run_v2_service" "renderer" {
  project  = var.project
  location = var.region
  name     = "ps-document-renderer"
  template {
    service_account                  = google_service_account.renderer.email
    execution_environment            = "EXECUTION_ENVIRONMENT_GEN2"
    timeout                          = "180s"
    max_instance_request_concurrency = 1
    scaling { max_instance_count = 8 }
    vpc_access {
      egress = "ALL_TRAFFIC"
      network_interfaces {
        network    = google_compute_network.render.name
        subnetwork = google_compute_subnetwork.render.name
      }
    }
    volumes {
      name = "signatures"
      gcs {
        bucket    = google_storage_bucket.signatures.name
        read_only = true
      }
    }
    containers {
      name       = "renderer"
      image      = var.renderer_image
      depends_on = ["scanner", "office"]
      ports { container_port = 8080 }
      resources { limits = { cpu = "1", memory = "1Gi" } }
    }
    containers {
      name  = "office"
      image = local.office
      args  = ["gotenberg", "--api-body-limit=21MB", "--api-disable-download-from", "--webhook-disable", "--chromium-disable-routes", "--pdfengines-disable-routes", "--libreoffice-deny-private-ips", "--libreoffice-deny-public-ips", "--libreoffice-restart-after=1"]
      resources { limits = { cpu = "1", memory = "1Gi" } }
      startup_probe {
        tcp_socket { port = 3000 }
      }
    }
    containers {
      name    = "scanner"
      image   = local.clam
      command = ["sh", "-ec"]
      args    = ["printf '%s\\n' 'Foreground yes' 'TCPSocket 3310' 'DatabaseDirectory /signatures' 'FailIfCvdOlderThan 3' 'AlertExceedsMax yes' 'StreamMaxLength 20M' 'MaxScanSize 110M' 'User clamav' >/tmp/scan.conf; exec clamd -c /tmp/scan.conf"]
      resources { limits = { cpu = "1", memory = "4Gi" } }
      volume_mounts {
        name       = "signatures"
        mount_path = "/signatures"
      }
      startup_probe {
        period_seconds    = 10
        failure_threshold = 24
        tcp_socket { port = 3310 }
      }
    }
  }
}
resource "google_cloud_run_v2_service_iam_member" "prepare" {
  project  = var.project
  location = var.region
  name     = google_cloud_run_v2_service.renderer.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${var.worker_account}"
}

resource "google_cloud_run_v2_job" "signatures" {
  name     = "ps-refresh-av-signatures"
  project  = var.project
  location = var.region
  template {
    template {
      service_account = google_service_account.updater.email
      timeout         = "1200s"
      volumes {
        name = "signatures"
        gcs { bucket = google_storage_bucket.signatures.name }
      }
      containers {
        image   = local.clam
        command = ["sh", "-ec"]
        # FreshClam loads the full database to test an update before publishing it.
        resources { limits = { cpu = "1", memory = "4Gi" } }
        args    = ["mkdir -p /tmp/db; cp /var/lib/clamav/*.cvd* /tmp/db/ 2>/dev/null || true; for f in /signatures/*.cvd* /signatures/*.cld*; do test ! -f \"$f\" || cp \"$f\" /tmp/db/; done; chown -R clamav /tmp/db; freshclam --datadir=/tmp/db --stdout; for f in /tmp/db/*.cld* /tmp/db/*.cvd*; do test ! -f \"$f\" || cp \"$f\" /signatures/; done"]
        volume_mounts {
          name       = "signatures"
          mount_path = "/signatures"
        }
      }
    }
  }
}
resource "google_cloud_run_v2_job_iam_member" "refresh" {
  project  = var.project
  location = var.region
  name     = google_cloud_run_v2_job.signatures.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.updater.email}"
}
resource "google_cloud_scheduler_job" "refresh" {
  project  = var.project
  region   = var.region
  name     = "ps-refresh-av-signatures"
  schedule = "0 */6 * * *"
  http_target {
    uri         = "https://run.googleapis.com/v2/${google_cloud_run_v2_job.signatures.id}:run"
    http_method = "POST"
    oauth_token { service_account_email = google_service_account.updater.email }
  }
}
resource "google_cloud_run_v2_service" "receiver" {
  project  = var.project
  location = var.region
  name     = "ps-document-events"
  ingress  = "INGRESS_TRAFFIC_INTERNAL_ONLY"
  template {
    service_account = var.worker_account
    scaling { max_instance_count = 3 }
    vpc_access {
      # The receiver needs the same allowlisted Atlas egress as the worker.
      egress = "ALL_TRAFFIC"
      network_interfaces {
        network    = var.worker_network
        subnetwork = var.worker_subnetwork
      }
    }
    containers {
      image   = var.worker_image
      command = ["uvicorn"]
      args    = ["personascore.sites.backend.document_events:app", "--host", "0.0.0.0", "--port", "8080"]
      dynamic "env" {
        for_each = merge(var.worker_environment, { QUARANTINE_BUCKET = var.quarantine_bucket, ARTIFACT_STORE_BACKEND = "gcs", TASK_QUEUE_BACKEND = "cloud_tasks" })
        content {
          name  = env.key
          value = env.value
        }
      }
      env {
        name = "MONGODB_URI"
        value_source {
          secret_key_ref {
            secret  = var.mongodb_secret
            version = "latest"
          }
        }
      }
    }
  }
}
resource "google_cloud_run_v2_service_iam_member" "events" {
  project  = var.project
  location = var.region
  name     = google_cloud_run_v2_service.receiver.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.events.email}"
}
resource "google_project_iam_member" "events" {
  project = var.project
  role    = "roles/eventarc.eventReceiver"
  member  = "serviceAccount:${google_service_account.events.email}"
}
data "google_storage_project_service_account" "storage" { project = var.project }
resource "google_project_iam_member" "publish" {
  project = var.project
  role    = "roles/pubsub.publisher"
  member  = "serviceAccount:${data.google_storage_project_service_account.storage.email_address}"
}
resource "google_eventarc_trigger" "uploaded" {
  project         = var.project
  location        = var.region
  name            = "ps-document-finalized"
  service_account = google_service_account.events.email
  depends_on      = [google_cloud_run_v2_service_iam_member.events, google_project_iam_member.events, google_project_iam_member.publish]
  matching_criteria {
    attribute = "type"
    value     = "google.cloud.storage.object.v1.finalized"
  }
  matching_criteria {
    attribute = "bucket"
    value     = google_storage_bucket.quarantine.name
  }
  destination {
    cloud_run_service {
      service = google_cloud_run_v2_service.receiver.name
      region  = var.region
    }
  }
}
output "document_origin" { value = google_cloud_run_v2_service.renderer.uri }
