# HƯỚNG DẪN SAO LƯU & PHỤC HỒI CƠ SỞ DỮ LIỆU (BACKUP & RESTORE)

**Hệ thống:** Smart Warehouse Management & Batch Traceability System with 3D Digital Twin
**Công nghệ DBMS:** PostgreSQL 16 (Docker) / PostgreSQL 18 (Local Dev)
**Công cụ đi kèm:** `scripts/backup_db.sh`, `scripts/restore_db.sh`

---

## 1. Kiến trúc An toàn Dữ liệu & Lưu ý Đặc biệt

Cơ sở dữ liệu `wms_db` gồm **36 bảng** và **5 PL/pgSQL Triggers** quan trọng:
- **2 bảng bất biến (Append-only):** `batch_events` và `audit_logs` được bảo vệ bởi trigger `trg_batch_events_immutable` và `trg_audit_logs_immutable` (`BEFORE UPDATE OR DELETE`).
- **3 trigger đồng bộ toàn vẹn:** `trg_warehouse_bins_wh_consistency`, `trg_inventory_stocks_consistency`, `trg_inventory_adjustments_consistency`.

Do các trigger bất biến chặn thao tác `UPDATE/DELETE` trực tiếp ở tầng SQL, quy trình sao lưu/phục hồi phải sử dụng **Custom Archive Format (`-Fc` / `--format=custom`)** với `--clean --if-exists --no-owner --no-acl` để `pg_restore` tái tạo sạch cấu trúc bảng trước khi nạp lại dữ liệu và kích hoạt lại trigger ở cuối tiến trình.

---

## 2. Mục tiêu Khôi phục (RPO / RTO)

| Môi trường | Tần suất Backup khuyến nghị | RPO tối đa | RTO mục tiêu | Lưu giữ (Retention) |
| :--- | :--- | :---: | :---: | :--- |
| **Production** | Full Daily (02:00 UTC) + Pre-Migration Snapshot | ≤ 24 giờ (hoặc ~0 nếu bật WAL Archiving) | ≤ 15 phút | 30 ngày Local + Off-site S3/NAS |
| **Staging / Demo** | Trước & sau mỗi lần test/reset lớn | Theo phiên | ≤ 5 phút | 7 bản gần nhất |

---

## 3. Thực hiện Backup

### 3.1. Sử dụng Script Chuẩn Hóa (Khuyến nghị)
Script `scripts/backup_db.sh` tự động phát hiện PostgreSQL chạy trong container `wms_postgres` hay trên máy local, nén bản sao lưu chuẩn PostgreSQL Custom Format, chạy `pg_restore --list` để kiểm tra tính đọc được của archive và tạo checksum `SHA-256`.

```bash
# Tự động phát hiện Docker (wms_postgres) hoặc Local PostgreSQL
./scripts/backup_db.sh

# Chỉ định rõ chế độ Docker và thư mục lưu trữ
./scripts/backup_db.sh --docker ./backups

# Chỉ định rõ chế độ Local PostgreSQL
./scripts/backup_db.sh --local ./backups

# Hoặc qua Makefile
make backup-db
```

Kết quả đầu ra trong thư mục `backups/` (được loại trừ khỏi Git trong `.gitignore`):
- `wms_wms_db_YYYYMMDD_HHMMSS.dump` (tệp nhị phân nén chuẩn `pg_dump -Fc`)
- `wms_wms_db_YYYYMMDD_HHMMSS.dump.sha256` (mã băm toàn vẹn `SHA-256`)

### 3.2. Lệnh `pg_dump` Thủ Công (Khi Cần Chạy Trực Tiếp)

**Trong Docker Compose:**
```bash
mkdir -p backups
docker exec -e PGPASSWORD="<POSTGRES_PASSWORD>" wms_postgres \
  pg_dump -U wms_user -d wms_db --format=custom --no-owner --no-acl \
  > backups/manual_$(date -u +%Y%m%d_%H%M%S).dump
```

**Trên Local PostgreSQL:**
```bash
PGPASSWORD="<POSTGRES_PASSWORD>" pg_dump \
  -h localhost -p 5432 -U wms_user -d wms_db \
  --format=custom --no-owner --no-acl \
  -f backups/manual_local.dump
```

### 3.3. Thiết lập Cron Backup Tự động (Production Linux)
```cron
# Chạy lúc 02:00 sáng mỗi ngày và giữ 14 bản sao lưu gần nhất
0 2 * * * cd /opt/smart-wms && ./scripts/backup_db.sh --docker /var/backups/smart-wms >> /var/log/wms-backup.log 2>&1
30 2 * * * find /var/backups/smart-wms -name "wms_*.dump*" -mtime +14 -delete
```

---

## 4. Quy trình Phục hồi (Restore Database)

> **QUAN TRỌNG:** Trước khi phục hồi trên môi trường Production, luôn **tạm dừng Backend (`docker compose stop backend`)** để tránh kết nối ghi dở dang và chạy lại bước kiểm tra Alembic revision sau khi phục hồi.

### 4.1. Phục hồi bằng Script Chuẩn Hóa
```bash
# 1. Tạm dừng Backend API để bảo đảm nhất quán giao dịch
docker compose stop backend

# 2. Phục hồi bản sao lưu (tự động kiểm tra SHA-256 trước khi ghi DB)
./scripts/restore_db.sh --docker backups/wms_wms_db_20261202_150000.dump --yes

# 3. Kiểm tra Schema & Khởi động lại Backend
docker compose --profile ops run --rm db-migrate
docker compose start backend
```

### 4.2. Phục hồi Thủ Công trên Môi trường Sạch (Clean DB)
```bash
docker exec -i -e PGPASSWORD="<POSTGRES_PASSWORD>" wms_postgres \
  pg_restore -U wms_user -d wms_db --clean --if-exists --no-owner --no-acl \
  < backups/wms_wms_db_20261202_150000.dump
```

### 4.3. Kiểm chứng Sau Phục hồi (Post-Restore Checklist)
1. Kiểm tra `alembic_version` khớp mã bản phát hành:
   ```bash
   docker exec wms_postgres psql -U wms_user -d wms_db -c "SELECT version_num FROM alembic_version;"
   ```
2. Kiểm tra đối soát tồn kho và bảo vệ trigger bất biến:
   ```bash
   docker exec wms_postgres psql -U wms_user -d wms_db -c \
     "SELECT COUNT(*) AS bins FROM warehouse_bins; SELECT COALESCE(SUM(qty_on_hand),0) AS on_hand FROM inventory_stocks;"
   ```
3. Kiểm tra endpoint sức khỏe hệ thống:
   ```bash
   curl -fsS http://localhost:8000/api/v1/health
   ```

