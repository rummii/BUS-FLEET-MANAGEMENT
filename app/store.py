from __future__ import annotations

import hmac
import hashlib
import json
import os
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator
from uuid import uuid4

from .domain import (
    COMPONENT_TYPES,
    CURRENCY,
    STOPOVER_TYPES,
    aggregate_trip,
    calculate_trip_cost,
    check_ledger_balance,
    cluster_informal_stops,
    invoice_checks,
    new_id,
    normalize_alias,
    normalize_bus_number,
    parse_timestamp,
    require_minor_unit,
    reverse_journal_lines,
    service_due,
    utc_now,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    event_version INTEGER NOT NULL DEFAULT 1,
    occurred_at TEXT NOT NULL,
    received_at TEXT NOT NULL,
    source TEXT NOT NULL,
    vehicle_id TEXT,
    trip_id TEXT,
    stopover_id TEXT,
    payload_json TEXT NOT NULL,
    raw_json TEXT,
    correlation_id TEXT,
    causation_id TEXT,
    actor_type TEXT NOT NULL DEFAULT 'system',
    actor_id TEXT NOT NULL DEFAULT 'sandbox',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_trip ON events(trip_id, occurred_at);
CREATE INDEX IF NOT EXISTS idx_events_vehicle ON events(vehicle_id, occurred_at);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type, occurred_at);

CREATE TABLE IF NOT EXISTS vehicles (
    vehicle_id TEXT PRIMARY KEY,
    bus_number TEXT NOT NULL,
    bus_number_normalized TEXT NOT NULL UNIQUE,
    plate_number TEXT,
    fleet_number TEXT,
    capacity INTEGER NOT NULL DEFAULT 30 CHECK(capacity >= 0),
    status TEXT NOT NULL DEFAULT 'available',
    vehicle_model TEXT,
    fuel_type TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vehicle_aliases (
    alias_id TEXT PRIMARY KEY,
    vehicle_id TEXT NOT NULL REFERENCES vehicles(vehicle_id),
    alias TEXT NOT NULL,
    alias_normalized TEXT NOT NULL,
    alias_kind TEXT NOT NULL DEFAULT 'bus_number',
    UNIQUE(alias_kind, alias_normalized)
);

CREATE TABLE IF NOT EXISTS staff (
    staff_id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    employee_number TEXT,
    employee_number_normalized TEXT UNIQUE,
    role TEXT NOT NULL DEFAULT 'conductor',
    phone TEXT,
    license_number TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_staff_role ON staff(role, status);
CREATE INDEX IF NOT EXISTS idx_staff_name ON staff(full_name);

CREATE TABLE IF NOT EXISTS trip_assignments (
    assignment_id TEXT PRIMARY KEY,
    trip_id TEXT NOT NULL,
    vehicle_id TEXT NOT NULL REFERENCES vehicles(vehicle_id),
    conductor_id TEXT,
    driver_id TEXT,
    assignment_type TEXT NOT NULL DEFAULT 'scheduled',
    status TEXT NOT NULL DEFAULT 'assigned',
    assigned_at TEXT NOT NULL,
    released_at TEXT,
    assigned_by TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assignment_trip ON trip_assignments(trip_id, status);
CREATE INDEX IF NOT EXISTS idx_assignment_vehicle ON trip_assignments(vehicle_id, status);

CREATE TABLE IF NOT EXISTS trips (
    trip_id TEXT PRIMARY KEY,
    vehicle_id TEXT NOT NULL REFERENCES vehicles(vehicle_id),
    conductor_id TEXT NOT NULL DEFAULT 'conductor-test',
    driver_id TEXT,
    route_name TEXT,
    province TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    scheduled_start_at TEXT,
    scheduled_trip_id TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    occupancy_start INTEGER NOT NULL DEFAULT 0 CHECK(occupancy_start >= 0),
    occupancy_end INTEGER CHECK(occupancy_end IS NULL OR occupancy_end >= 0),
    odometer_start REAL,
    odometer_end REAL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS location_events (
    event_id TEXT PRIMARY KEY,
    vehicle_id TEXT NOT NULL,
    trip_id TEXT,
    timestamp TEXT NOT NULL,
    received_at TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    accuracy_meters REAL,
    speed_meters_per_second REAL,
    heading_degrees REAL,
    odometer REAL,
    sequence INTEGER,
    source TEXT NOT NULL DEFAULT 'android_phone',
    device_id TEXT,
    raw_json TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_location_trip_time ON location_events(trip_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_location_vehicle_time ON location_events(vehicle_id, timestamp);

CREATE TABLE IF NOT EXISTS vehicle_current_location (
    vehicle_id TEXT PRIMARY KEY,
    trip_id TEXT,
    timestamp TEXT NOT NULL,
    received_at TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    accuracy_meters REAL,
    speed_meters_per_second REAL,
    heading_degrees REAL,
    odometer REAL,
    source TEXT NOT NULL,
    source_timestamp TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stopovers (
    stopover_id TEXT PRIMARY KEY,
    trip_id TEXT NOT NULL,
    vehicle_id TEXT NOT NULL,
    stopover_sequence INTEGER NOT NULL DEFAULT 1,
    start_time TEXT NOT NULL,
    end_time TEXT,
    duration_seconds INTEGER CHECK(duration_seconds IS NULL OR duration_seconds >= 0),
    latitude REAL,
    longitude REAL,
    accuracy_meters REAL,
    location_name TEXT,
    location_name_source TEXT NOT NULL DEFAULT 'unknown',
    stopover_type TEXT NOT NULL DEFAULT 'unknown',
    type_confidence REAL NOT NULL DEFAULT 0.0,
    detection_status TEXT NOT NULL DEFAULT 'candidate',
    boarding INTEGER CHECK(boarding IS NULL OR boarding >= 0),
    alighting INTEGER CHECK(alighting IS NULL OR alighting >= 0),
    occupancy_before INTEGER CHECK(occupancy_before IS NULL OR occupancy_before >= 0),
    occupancy_after INTEGER CHECK(occupancy_after IS NULL OR occupancy_after >= 0),
    paying INTEGER CHECK(paying IS NULL OR paying >= 0),
    free INTEGER CHECK(free IS NULL OR free >= 0),
    rejected INTEGER CHECK(rejected IS NULL OR rejected >= 0),
    revenue_minor INTEGER CHECK(revenue_minor IS NULL OR revenue_minor >= 0),
    revenue_recorded INTEGER NOT NULL DEFAULT 0,
    revenue_verified INTEGER NOT NULL DEFAULT 0,
    counts_recorded INTEGER NOT NULL DEFAULT 0,
    payment_type TEXT NOT NULL DEFAULT 'unknown',
    fare_type TEXT NOT NULL DEFAULT 'unknown',
    currency TEXT NOT NULL DEFAULT 'USD',
    conditional_reason TEXT,
    note TEXT,
    source TEXT NOT NULL DEFAULT 'conductor',
    evidence_json TEXT NOT NULL DEFAULT '[]',
    conductor_confirmed INTEGER NOT NULL DEFAULT 0,
    correction_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_stopover_trip ON stopovers(trip_id, start_time);

CREATE TABLE IF NOT EXISTS stopover_corrections (
    correction_id TEXT PRIMARY KEY,
    stopover_id TEXT NOT NULL,
    field_name TEXT NOT NULL,
    original_value_json TEXT,
    corrected_value_json TEXT,
    reason TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    actor_id TEXT NOT NULL,
    approved_by TEXT,
    created_at TEXT NOT NULL,
    correction_of TEXT
);

CREATE TABLE IF NOT EXISTS conductor_remittances (
    remittance_id TEXT PRIMARY KEY,
    trip_id TEXT,
    conductor_id TEXT NOT NULL,
    shift_id TEXT,
    amount_minor INTEGER NOT NULL CHECK(amount_minor >= 0),
    currency TEXT NOT NULL DEFAULT 'USD',
    payment_type TEXT NOT NULL DEFAULT 'cash',
    remitted_at TEXT NOT NULL,
    remitted_to TEXT,
    receipt_reference TEXT,
    verified INTEGER NOT NULL DEFAULT 0,
    verified_by TEXT,
    correction_of TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fuel_records (
    fuel_record_id TEXT PRIMARY KEY,
    vehicle_id TEXT NOT NULL,
    trip_id TEXT,
    timestamp TEXT NOT NULL,
    quantity REAL CHECK(quantity IS NULL OR quantity >= 0),
    unit TEXT NOT NULL DEFAULT 'liters',
    price_per_unit_minor INTEGER CHECK(price_per_unit_minor IS NULL OR price_per_unit_minor >= 0),
    total_minor INTEGER CHECK(total_minor IS NULL OR total_minor >= 0),
    currency TEXT NOT NULL DEFAULT 'USD',
    odometer REAL,
    vendor TEXT,
    receipt_reference TEXT,
    source_document TEXT,
    invoice_id TEXT,
    payment_status TEXT NOT NULL DEFAULT 'unpaid',
    verified INTEGER NOT NULL DEFAULT 0,
    verified_by TEXT,
    correction_of TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS odometer_readings (
    reading_id TEXT PRIMARY KEY,
    vehicle_id TEXT NOT NULL,
    trip_id TEXT,
    timestamp TEXT NOT NULL,
    odometer REAL NOT NULL CHECK(odometer >= 0),
    engine_hours REAL CHECK(engine_hours IS NULL OR engine_hours >= 0),
    source TEXT NOT NULL DEFAULT 'conductor',
    verified INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS maintenance_components (
    component_id TEXT PRIMARY KEY,
    vehicle_id TEXT NOT NULL,
    component_type TEXT NOT NULL,
    name TEXT,
    position TEXT,
    serial_number TEXT,
    manufacturer TEXT,
    model TEXT,
    status TEXT NOT NULL DEFAULT 'installed',
    condition_status TEXT NOT NULL DEFAULT 'unknown',
    condition_value REAL,
    condition_threshold REAL,
    installed_at TEXT,
    installation_odometer REAL,
    removed_at TEXT,
    removed_odometer REAL,
    replacement_component_id TEXT,
    current_odometer REAL,
    current_engine_hours REAL,
    last_service_at TEXT,
    last_service_odometer REAL,
    last_service_engine_hours REAL,
    next_due_at TEXT,
    next_due_odometer REAL,
    next_due_engine_hours REAL,
    service_interval_km REAL,
    service_interval_hours REAL,
    service_interval_days INTEGER,
    expected_life_km REAL,
    expected_life_days INTEGER,
    replacement_cost_minor INTEGER CHECK(replacement_cost_minor IS NULL OR replacement_cost_minor >= 0),
    inspection_required INTEGER NOT NULL DEFAULT 0,
    safety_critical INTEGER NOT NULL DEFAULT 0,
    priority TEXT NOT NULL DEFAULT 'routine',
    policy_source TEXT NOT NULL DEFAULT 'operator',
    policy_version TEXT,
    warranty TEXT,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS service_events (
    service_event_id TEXT PRIMARY KEY,
    vehicle_id TEXT NOT NULL,
    component_id TEXT,
    service_type TEXT NOT NULL DEFAULT 'inspect',
    service_name TEXT,
    performed_at TEXT NOT NULL,
    odometer REAL,
    engine_hours REAL,
    mechanic_id TEXT,
    vendor TEXT,
    work_order_id TEXT,
    condition_before TEXT,
    condition_after TEXT,
    measured_value REAL,
    parts_json TEXT NOT NULL DEFAULT '[]',
    parts_cost_minor INTEGER CHECK(parts_cost_minor IS NULL OR parts_cost_minor >= 0),
    labor_cost_minor INTEGER CHECK(labor_cost_minor IS NULL OR labor_cost_minor >= 0),
    total_cost_minor INTEGER CHECK(total_cost_minor IS NULL OR total_cost_minor >= 0),
    currency TEXT NOT NULL DEFAULT 'USD',
    evidence_json TEXT NOT NULL DEFAULT '[]',
    verified INTEGER NOT NULL DEFAULT 0,
    verified_by TEXT,
    correction_of TEXT,
    correction_reason TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS work_orders (
    work_order_id TEXT PRIMARY KEY,
    vehicle_id TEXT NOT NULL,
    component_id TEXT,
    title TEXT NOT NULL,
    service_type TEXT NOT NULL DEFAULT 'inspect',
    description TEXT,
    priority TEXT NOT NULL DEFAULT 'routine',
    safety_critical INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'proposed',
    created_by TEXT NOT NULL DEFAULT 'mechanic-test',
    assigned_to TEXT,
    vendor TEXT,
    created_at TEXT NOT NULL,
    scheduled_at TEXT,
    completed_at TEXT,
    approved_by TEXT,
    approved_at TEXT,
    estimated_cost_minor INTEGER CHECK(estimated_cost_minor IS NULL OR estimated_cost_minor >= 0),
    actual_cost_minor INTEGER CHECK(actual_cost_minor IS NULL OR actual_cost_minor >= 0),
    currency TEXT NOT NULL DEFAULT 'USD',
    invoice_id TEXT,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT,
    correction_of TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS invoices (
    invoice_id TEXT PRIMARY KEY,
    vendor TEXT NOT NULL,
    invoice_number TEXT NOT NULL,
    invoice_date TEXT NOT NULL,
    vehicle_id TEXT,
    component_id TEXT,
    work_order_id TEXT,
    amount_minor INTEGER NOT NULL CHECK(amount_minor >= 0),
    tax_minor INTEGER NOT NULL DEFAULT 0 CHECK(tax_minor >= 0),
    discount_minor INTEGER NOT NULL DEFAULT 0 CHECK(discount_minor >= 0),
    total_minor INTEGER NOT NULL CHECK(total_minor >= 0),
    currency TEXT NOT NULL DEFAULT 'USD',
    receipt_reference TEXT,
    source_document TEXT,
    payment_status TEXT NOT NULL DEFAULT 'unpaid',
    verified INTEGER NOT NULL DEFAULT 0,
    verified_by TEXT,
    approved_by TEXT,
    created_by TEXT NOT NULL DEFAULT 'mechanic-test',
    created_at TEXT NOT NULL,
    correction_of TEXT,
    correction_reason TEXT,
    paid_at TEXT,
    reconciliation_status TEXT NOT NULL DEFAULT 'unreconciled'
);

CREATE TABLE IF NOT EXISTS ledger_accounts (
    account TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    account_type TEXT NOT NULL,
    normal_balance TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS journals (
    journal_id TEXT PRIMARY KEY,
    source_type TEXT NOT NULL,
    source_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    posted_at TEXT NOT NULL,
    currency TEXT NOT NULL DEFAULT 'USD',
    memo TEXT,
    created_by TEXT NOT NULL,
    approved_by TEXT,
    correlation_id TEXT,
    reversal_of TEXT,
    reversal_reason TEXT,
    status TEXT NOT NULL DEFAULT 'posted',
    accounting_period TEXT NOT NULL,
    source_event_id TEXT,
    UNIQUE(source_type, source_id, event_type)
);

CREATE TABLE IF NOT EXISTS journal_lines (
    journal_line_id TEXT PRIMARY KEY,
    journal_id TEXT NOT NULL REFERENCES journals(journal_id),
    account TEXT NOT NULL REFERENCES ledger_accounts(account),
    debit_minor INTEGER NOT NULL DEFAULT 0 CHECK(debit_minor >= 0),
    credit_minor INTEGER NOT NULL DEFAULT 0 CHECK(credit_minor >= 0),
    description TEXT,
    vehicle_id TEXT,
    trip_id TEXT,
    component_id TEXT,
    conductor_id TEXT,
    cost_center TEXT,
    CHECK(NOT (debit_minor > 0 AND credit_minor > 0)),
    CHECK(debit_minor > 0 OR credit_minor > 0)
);

CREATE TABLE IF NOT EXISTS accounting_periods (
    period TEXT PRIMARY KEY,
    status TEXT NOT NULL DEFAULT 'open'
);

CREATE TABLE IF NOT EXISTS reports (
    report_id TEXT PRIMARY KEY,
    report_type TEXT NOT NULL,
    scope_type TEXT NOT NULL,
    scope_id TEXT,
    generated_at TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    payload_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    review_status TEXT NOT NULL DEFAULT 'draft',
    reviewed_by TEXT,
    corrections_json TEXT NOT NULL DEFAULT '[]',
    source_event_ids_json TEXT NOT NULL DEFAULT '[]',
    model_version TEXT NOT NULL DEFAULT 'local-evidence-drafter-v1',
    prompt_version TEXT NOT NULL DEFAULT 'provincial-audit-v1',
    schema_version INTEGER NOT NULL DEFAULT 1,
    policy_version TEXT NOT NULL DEFAULT 'prototype-v1'
);

CREATE TABLE IF NOT EXISTS scheduled_trips (
    trip_id TEXT PRIMARY KEY,
    vehicle_id TEXT NOT NULL,
    route_name TEXT NOT NULL,
    scheduled_start TEXT NOT NULL,
    scheduled_end TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK(capacity >= 0),
    fare_minor INTEGER NOT NULL CHECK(fare_minor >= 0),
    currency TEXT NOT NULL DEFAULT 'USD',
    created_at TEXT NOT NULL,
    origin TEXT,
    destination TEXT,
    bus_type TEXT,
    trip_code TEXT,
    operator TEXT,
    amenities_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS reservations (
    reservation_id TEXT PRIMARY KEY,
    trip_id TEXT NOT NULL REFERENCES scheduled_trips(trip_id),
    customer_name TEXT NOT NULL,
    customer_contact TEXT,
    seat_number INTEGER NOT NULL CHECK(seat_number >= 1),
    status TEXT NOT NULL DEFAULT 'held',
    hold_expires_at TEXT,
    price_minor INTEGER NOT NULL CHECK(price_minor >= 0),
    currency TEXT NOT NULL DEFAULT 'USD',
    payment_status TEXT NOT NULL DEFAULT 'unpaid',
    payment_reference TEXT,
    created_at TEXT NOT NULL,
    confirmed_at TEXT,
    checked_in_at TEXT,
    cancelled_at TEXT,
    refund_status TEXT NOT NULL DEFAULT 'not_applicable',
    no_show INTEGER NOT NULL DEFAULT 0,
    walk_on INTEGER NOT NULL DEFAULT 0,
    pickup TEXT,
    dropoff TEXT,
    passenger_count INTEGER NOT NULL DEFAULT 1 CHECK(passenger_count >= 1)
);

CREATE TABLE IF NOT EXISTS payments (
    payment_id TEXT PRIMARY KEY,
    reservation_id TEXT NOT NULL REFERENCES reservations(reservation_id),
    provider TEXT NOT NULL DEFAULT 'sandbox',
    provider_payment_id TEXT,
    amount_minor INTEGER NOT NULL CHECK(amount_minor >= 0),
    currency TEXT NOT NULL,
    status TEXT NOT NULL,
    idempotency_key TEXT UNIQUE,
    created_at TEXT NOT NULL,
    paid_at TEXT,
    refunded_at TEXT
);

CREATE TABLE IF NOT EXISTS tickets (
    ticket_id TEXT PRIMARY KEY,
    reservation_id TEXT NOT NULL UNIQUE REFERENCES reservations(reservation_id),
    trip_id TEXT NOT NULL,
    seat_number INTEGER NOT NULL,
    credential TEXT NOT NULL UNIQUE,
    version INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'valid',
    issued_at TEXT NOT NULL,
    checked_in_at TEXT,
    cancelled_at TEXT,
    revoked_at TEXT
);

CREATE TABLE IF NOT EXISTS processed_events (
    consumer TEXT NOT NULL,
    event_id TEXT NOT NULL,
    processed_at TEXT NOT NULL,
    PRIMARY KEY(consumer,event_id)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_reservations_active_seat
    ON reservations(trip_id,seat_number)
    WHERE status IN ('held','confirmed','checked_in');

CREATE TABLE IF NOT EXISTS occupancy_checkpoints (
    checkpoint_id TEXT PRIMARY KEY,
    trip_id TEXT NOT NULL,
    vehicle_id TEXT NOT NULL,
    conductor_id TEXT NOT NULL,
    total_onboard INTEGER NOT NULL CHECK(total_onboard >= 0),
    checkpoint_name TEXT NOT NULL DEFAULT 'conductor_triggered_midpoint',
    timestamp TEXT NOT NULL,
    latitude REAL,
    longitude REAL,
    accuracy_meters REAL,
    source TEXT NOT NULL DEFAULT 'conductor',
    confidence REAL,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    source_disagreement_json TEXT NOT NULL DEFAULT '[]',
    unknowns_json TEXT NOT NULL DEFAULT '[]',
    currency TEXT NOT NULL DEFAULT 'USD',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_checkpoint_trip ON occupancy_checkpoints(trip_id, timestamp);

CREATE TABLE IF NOT EXISTS conductor_collected_cash (
    collection_id TEXT PRIMARY KEY,
    trip_id TEXT NOT NULL,
    conductor_id TEXT NOT NULL,
    stopover_id TEXT,
    amount_minor INTEGER NOT NULL CHECK(amount_minor >= 0),
    currency TEXT NOT NULL DEFAULT 'USD',
    payment_type TEXT NOT NULL DEFAULT 'cash',
    fare_source TEXT NOT NULL DEFAULT 'conductor_passenger_agreement',
    suggested_fare_minor INTEGER,
    agreed_fare_minor INTEGER,
    paying INTEGER CHECK(paying IS NULL OR paying >= 0),
    free INTEGER CHECK(free IS NULL OR free >= 0),
    rejected INTEGER CHECK(rejected IS NULL OR rejected >= 0),
    receipt_qr_id TEXT,
    printable_receipt_issued INTEGER NOT NULL DEFAULT 0,
    collected_at TEXT NOT NULL,
    location_latitude REAL,
    location_longitude REAL,
    location_accuracy_meters REAL,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    source TEXT NOT NULL DEFAULT 'conductor',
    payment_status TEXT NOT NULL DEFAULT 'conductor_collected_cash_pending_reconciliation',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_collected_cash_trip ON conductor_collected_cash(trip_id, collected_at);

CREATE TABLE IF NOT EXISTS printable_receipt_qrs (
    receipt_qr_id TEXT PRIMARY KEY,
    receipt_id TEXT NOT NULL UNIQUE,
    trip_id TEXT NOT NULL,
    vehicle_id TEXT NOT NULL,
    conductor_id TEXT NOT NULL,
    ticket_id TEXT,
    payment_transaction_id TEXT,
    payment_event_id TEXT,
    revenue_minor INTEGER,
    currency TEXT NOT NULL DEFAULT 'USD',
    payment_type TEXT NOT NULL DEFAULT 'cash',
    receipt_reference TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    random TEXT NOT NULL,
    signature TEXT NOT NULL,
    issued_at TEXT NOT NULL,
    expires_at TEXT,
    status TEXT NOT NULL DEFAULT 'issued',
    revoked_at TEXT,
    revoked_reason TEXT,
    scanned_at TEXT,
    scanned_by TEXT,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_receipt_qr_trip ON printable_receipt_qrs(trip_id, issued_at);
CREATE INDEX IF NOT EXISTS idx_receipt_qr_receipt_id ON printable_receipt_qrs(receipt_id);

CREATE TABLE IF NOT EXISTS vehicle_geofences (
    geofence_id TEXT PRIMARY KEY,
    vehicle_id TEXT NOT NULL,
    depot_latitude REAL NOT NULL,
    depot_longitude REAL NOT NULL,
    depot_radius_meters REAL NOT NULL CHECK(depot_radius_meters >= 50),
    geofence_name TEXT NOT NULL DEFAULT 'depot',
    active INTEGER NOT NULL DEFAULT 1,
    set_by_admin TEXT NOT NULL,
    set_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_geofence_vehicle ON vehicle_geofences(vehicle_id, active);

CREATE TABLE IF NOT EXISTS apc_counts (
    apc_count_id TEXT PRIMARY KEY,
    trip_id TEXT NOT NULL,
    vehicle_id TEXT NOT NULL,
    stopover_id TEXT,
    stop_sequence INTEGER,
    stop_latitude REAL,
    stop_longitude REAL,
    boarding_count INTEGER NOT NULL CHECK(boarding_count >= 0),
    alighting_count INTEGER NOT NULL CHECK(alighting_count >= 0),
    timestamp TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'apc_sensor',
    sensor_id TEXT,
    camera_id TEXT,
    confidence REAL,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_apc_trip ON apc_counts(trip_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_apc_vehicle ON apc_counts(vehicle_id, timestamp);

CREATE TABLE IF NOT EXISTS nvrs (
    nvr_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    make TEXT,
    model TEXT,
    serial_number TEXT,
    ip_address TEXT,
    port INTEGER CHECK(port IS NULL OR port >= 0),
    rtsp_port INTEGER CHECK(rtsp_port IS NULL OR rtsp_port >= 0),
    onvif_port INTEGER CHECK(onvif_port IS NULL OR onvif_port >= 0),
    storage_path TEXT,
    retention_days INTEGER CHECK(retention_days IS NULL OR retention_days >= 0),
    storage_total_gb REAL CHECK(storage_total_gb IS NULL OR storage_total_gb >= 0),
    storage_used_gb REAL CHECK(storage_used_gb IS NULL OR storage_used_gb >= 0),
    status TEXT NOT NULL DEFAULT 'online',
    vehicle_id TEXT REFERENCES vehicles(vehicle_id),
    firmware_version TEXT,
    last_heartbeat TEXT,
    last_sync TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_nvr_status ON nvrs(status);
CREATE INDEX IF NOT EXISTS idx_nvr_vehicle ON nvrs(vehicle_id);

CREATE TABLE IF NOT EXISTS bus_devices (
    device_id TEXT PRIMARY KEY,
    vehicle_id TEXT NOT NULL REFERENCES vehicles(vehicle_id),
    role TEXT NOT NULL CHECK(role IN ('onboard_computer','conductor_pda')),
    label TEXT,
    printer_model TEXT,
    firmware_version TEXT,
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','revoked')),
    last_seen_at TEXT,
    last_battery_percent REAL,
    last_temperature_c REAL,
    last_network_type TEXT,
    provisioned_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_bus_device_active_vehicle_role
    ON bus_devices(vehicle_id, role) WHERE status='active';
CREATE INDEX IF NOT EXISTS idx_bus_devices_vehicle ON bus_devices(vehicle_id);

-- Conductor PDA positions live here, NEVER in vehicle_current_location:
-- a PDA fix must not move the bus marker. Proximity to the bus's own last
-- recorded fix is computed at ingest (admin's lost-device aid).
CREATE TABLE IF NOT EXISTS conductor_device_locations (
    event_id TEXT PRIMARY KEY,
    device_id TEXT NOT NULL REFERENCES bus_devices(device_id),
    vehicle_id TEXT NOT NULL,
    trip_id TEXT,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    accuracy_meters REAL,
    speed_meters_per_second REAL,
    heading_degrees REAL,
    sequence INTEGER,
    timestamp TEXT NOT NULL,
    received_at TEXT NOT NULL,
    proximity_status TEXT NOT NULL CHECK(proximity_status IN ('near_bus','far_from_bus','bus_location_not_recorded')),
    distance_to_bus_m REAL,
    bus_recorded_at TEXT,
    source TEXT NOT NULL DEFAULT 'conductor_pda',
    raw_json TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conductor_loc_device_time ON conductor_device_locations(device_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_conductor_loc_vehicle_time ON conductor_device_locations(vehicle_id, timestamp);

CREATE TABLE IF NOT EXISTS nvr_cameras (
    camera_id TEXT PRIMARY KEY,
    nvr_id TEXT REFERENCES nvrs(nvr_id),
    vehicle_id TEXT NOT NULL REFERENCES vehicles(vehicle_id),
    name TEXT NOT NULL,
    position TEXT NOT NULL CHECK(position IN ('doorway','exit','full','narrow')),
    direction TEXT NOT NULL CHECK(direction IN ('in','out','both')),
    rtsp_url TEXT,
    stream_type TEXT CHECK(stream_type IN ('rtsp','mjpeg','hls')),
    resolution TEXT,
    fps REAL CHECK(fps IS NULL OR fps >= 0),
    analytics_enabled INTEGER NOT NULL DEFAULT 0,
    confidence_threshold REAL CHECK(confidence_threshold IS NULL OR confidence_threshold >= 0 AND confidence_threshold <= 1),
    status TEXT NOT NULL DEFAULT 'active',
    last_frame_at TEXT,
    health_status TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_camera_nvr ON nvr_cameras(nvr_id, status);
CREATE INDEX IF NOT EXISTS idx_camera_vehicle ON nvr_cameras(vehicle_id, status);
CREATE INDEX IF NOT EXISTS idx_camera_status ON nvr_cameras(status);

CREATE TABLE IF NOT EXISTS cash_handover_records (
    handover_id TEXT PRIMARY KEY,
    trip_id TEXT NOT NULL,
    vehicle_id TEXT NOT NULL,
    conductor_id TEXT NOT NULL,
    admin_id TEXT,
    amount_minor INTEGER NOT NULL CHECK(amount_minor >= 0),
    currency TEXT NOT NULL DEFAULT 'USD',
    collected_by_conductor_minor INTEGER NOT NULL CHECK(collected_by_conductor_minor >= 0),
    agreed_by_admin_minor INTEGER,
    handover_timestamp TEXT NOT NULL,
    receipt_reference TEXT,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    shortage_minor INTEGER,
    overage_minor INTEGER,
    notes TEXT,
    status TEXT NOT NULL DEFAULT 'pending_review',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cash_handover_trip ON cash_handover_records(trip_id);
CREATE INDEX IF NOT EXISTS idx_cash_handover_conductor ON cash_handover_records(conductor_id);
CREATE INDEX IF NOT EXISTS idx_cash_handover_admin ON cash_handover_records(admin_id);

CREATE TABLE IF NOT EXISTS offline_event_queue (
    queue_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    occurred_at TEXT,
    received_at TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'offline_queue',
    vehicle_id TEXT,
    trip_id TEXT,
    device_id TEXT,
    retry_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    synced INTEGER NOT NULL DEFAULT 0,
    synced_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_offline_unsynced ON offline_event_queue(synced, created_at);
CREATE INDEX IF NOT EXISTS idx_offline_vehicle ON offline_event_queue(vehicle_id, created_at);

CREATE TABLE IF NOT EXISTS trip_auto_detection (
    detection_id TEXT PRIMARY KEY,
    trip_id TEXT,
    vehicle_id TEXT NOT NULL,
    detection_type TEXT NOT NULL CHECK(detection_type IN ('trip_start', 'trip_end')),
    trigger_reason TEXT NOT NULL,
    geofence_id TEXT,
    latitude REAL,
    longitude REAL,
    timestamp TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'system_auto',
    confirmed INTEGER NOT NULL DEFAULT 0,
    confirmed_by TEXT,
    confirmed_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_auto_detect_trip ON trip_auto_detection(trip_id);
CREATE INDEX IF NOT EXISTS idx_auto_detect_vehicle ON trip_auto_detection(vehicle_id, timestamp);

CREATE TABLE IF NOT EXISTS checkpoint_schedules (
    schedule_id TEXT PRIMARY KEY,
    trip_id TEXT NOT NULL,
    vehicle_id TEXT NOT NULL,
    checkpoint_sequence INTEGER NOT NULL CHECK(checkpoint_sequence >= 1),
    scheduled_at TEXT NOT NULL,
    latitude REAL,
    longitude REAL,
    status TEXT NOT NULL DEFAULT 'pending',
    completed_at TEXT,
    total_onboard INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_checkpoint_schedule_trip ON checkpoint_schedules(trip_id, checkpoint_sequence);

CREATE TABLE IF NOT EXISTS onboarding_tickets (
    ticket_id TEXT PRIMARY KEY,
    trip_id TEXT NOT NULL,
    vehicle_id TEXT NOT NULL,
    conductor_id TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    random TEXT NOT NULL,
    signature TEXT NOT NULL,
    boarding_location_name TEXT,
    boarding_latitude REAL,
    boarding_longitude REAL,
    boarding_accuracy_meters REAL,
    boarding_timestamp TEXT NOT NULL,
    expires_at TEXT,
    status TEXT NOT NULL DEFAULT 'issued',
    scanned_at TEXT,
    scanned_by TEXT,
    alighting_location_name TEXT,
    alighting_timestamp TEXT,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_onboarding_ticket_trip ON onboarding_tickets(trip_id, created_at);
CREATE INDEX IF NOT EXISTS idx_onboarding_ticket_status ON onboarding_tickets(status);

CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT,'events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT,'events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS journals_no_update BEFORE UPDATE ON journals
BEGIN SELECT RAISE(ABORT,'posted journals are immutable'); END;
CREATE TRIGGER IF NOT EXISTS journals_no_delete BEFORE DELETE ON journals
BEGIN SELECT RAISE(ABORT,'posted journals are immutable'); END;
CREATE TRIGGER IF NOT EXISTS journal_lines_no_update BEFORE UPDATE ON journal_lines
BEGIN SELECT RAISE(ABORT,'posted journal lines are immutable'); END;
CREATE TRIGGER IF NOT EXISTS journal_lines_no_delete BEFORE DELETE ON journal_lines
BEGIN SELECT RAISE(ABORT,'posted journal lines are immutable'); END;

CREATE TABLE IF NOT EXISTS staff_certifications (
    cert_id TEXT PRIMARY KEY,
    staff_id TEXT NOT NULL REFERENCES staff(staff_id),
    cert_type TEXT NOT NULL,
    cert_number TEXT,
    issued_at TEXT,
    expires_at TEXT,
    issuing_authority TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_staff_cert_staff ON staff_certifications(staff_id, status);
CREATE INDEX IF NOT EXISTS idx_staff_cert_type ON staff_certifications(cert_type, status);

CREATE TABLE IF NOT EXISTS trip_crew (
    crew_id TEXT PRIMARY KEY,
    trip_id TEXT NOT NULL,
    staff_id TEXT NOT NULL REFERENCES staff(staff_id),
    position TEXT NOT NULL,
    duty_role TEXT NOT NULL DEFAULT 'on_board',
    check_in_at TEXT,
    check_out_at TEXT,
    duty_start TEXT,
    duty_end TEXT,
    status TEXT NOT NULL DEFAULT 'assigned',
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trip_crew_trip ON trip_crew(trip_id, status);
CREATE INDEX IF NOT EXISTS idx_trip_crew_staff ON trip_crew(staff_id, status);

CREATE TABLE IF NOT EXISTS crew_availability (
    availability_id TEXT PRIMARY KEY,
    staff_id TEXT NOT NULL REFERENCES staff(staff_id),
    start_at TEXT NOT NULL,
    end_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'available',
    trip_id TEXT,
    notes TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_crew_availability_staff ON crew_availability(staff_id, start_at, end_at);

CREATE TABLE IF NOT EXISTS report_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    report_id TEXT NOT NULL REFERENCES reports(report_id),
    report_version INTEGER NOT NULL,
    payload_hash TEXT NOT NULL,
    signature TEXT NOT NULL,
    signing_key_id TEXT,
    signed_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_report_snapshots_report ON report_snapshots(report_id, report_version);
CREATE TRIGGER IF NOT EXISTS report_snapshots_no_update BEFORE UPDATE ON report_snapshots
BEGIN SELECT RAISE(ABORT,'report snapshots are immutable'); END;
CREATE TRIGGER IF NOT EXISTS report_snapshots_no_delete BEFORE DELETE ON report_snapshots
BEGIN SELECT RAISE(ABORT,'report snapshots are immutable'); END;

CREATE TABLE IF NOT EXISTS vehicle_maintenance_plan (
    plan_id TEXT PRIMARY KEY,
    vehicle_id TEXT NOT NULL REFERENCES vehicles(vehicle_id),
    bus_type TEXT NOT NULL,
    manufacturer TEXT,
    model TEXT,
    year INTEGER CHECK(year IS NULL OR year >= 1900),
    current_odometer_km REAL CHECK(current_odometer_km IS NULL OR current_odometer_km >= 0),
    current_engine_hours REAL CHECK(current_engine_hours IS NULL OR current_engine_hours >= 0),
    last_service_at TEXT,
    last_service_odometer_km REAL CHECK(last_service_odometer_km IS NULL OR last_service_odometer_km >= 0),
    last_service_engine_hours REAL CHECK(last_service_engine_hours IS NULL OR last_service_engine_hours >= 0),
    oil_change_interval_km REAL CHECK(oil_change_interval_km IS NULL OR oil_change_interval_km >= 0),
    oil_change_interval_hours REAL CHECK(oil_change_interval_hours IS NULL OR oil_change_interval_hours >= 0),
    oil_change_interval_days INTEGER CHECK(oil_change_interval_days IS NULL OR oil_change_interval_days >= 0),
    service_interval_km REAL CHECK(service_interval_km IS NULL OR service_interval_km >= 0),
    service_interval_days INTEGER CHECK(service_interval_days IS NULL OR service_interval_days >= 0),
    tire_rotation_interval_km REAL CHECK(tire_rotation_interval_km IS NULL OR tire_rotation_interval_km >= 0),
    brake_inspection_interval_km REAL CHECK(brake_inspection_interval_km IS NULL OR brake_inspection_interval_km >= 0),
    next_oil_change_due_km REAL,
    next_service_due_km REAL,
    next_tire_rotation_due_km REAL,
    next_brake_inspection_due_km REAL,
    status TEXT NOT NULL DEFAULT 'active',
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_maintenance_plan_vehicle ON vehicle_maintenance_plan(vehicle_id);
CREATE INDEX IF NOT EXISTS idx_maintenance_plan_status ON vehicle_maintenance_plan(status);

CREATE TABLE IF NOT EXISTS service_reminders (
    reminder_id TEXT PRIMARY KEY,
    vehicle_id TEXT NOT NULL REFERENCES vehicles(vehicle_id),
    plan_id TEXT REFERENCES vehicle_maintenance_plan(plan_id),
    reminder_type TEXT NOT NULL,
    description TEXT NOT NULL,
    due_odometer_km REAL CHECK(due_odometer_km IS NULL OR due_odometer_km >= 0),
    due_date TEXT,
    current_odometer_km_at_creation REAL CHECK(current_odometer_km_at_creation IS NULL OR current_odometer_km_at_creation >= 0),
    km_remaining REAL CHECK(km_remaining IS NULL OR km_remaining >= 0),
    status TEXT NOT NULL DEFAULT 'pending',
    acknowledged_at TEXT,
    acknowledged_by TEXT,
    completed_at TEXT,
    completed_by TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_service_reminders_vehicle ON service_reminders(vehicle_id, status);
CREATE INDEX IF NOT EXISTS idx_service_reminders_due ON service_reminders(due_odometer_km, status);
"""

SEED_ACCOUNTS = [
    ("cash", "Cash", "asset", "debit"),
    ("bank", "Bank", "asset", "debit"),
    ("conductor_cash_clearing", "Cash in Conductor Custody", "asset", "debit"),
    ("payment_gateway_clearing", "Payment Gateway Clearing", "asset", "debit"),
    ("accounts_payable", "Accounts Payable", "liability", "credit"),
    ("tax_payable", "Tax Payable", "liability", "credit"),
    ("deferred_revenue", "Deferred Revenue", "liability", "credit"),
    ("passenger_revenue", "Passenger Revenue", "revenue", "credit"),
    ("fuel_expense", "Fuel Expense", "expense", "debit"),
    ("maintenance_expense", "Maintenance Expense", "expense", "debit"),
    ("tire_expense", "Tire Expense", "expense", "debit"),
    ("brake_expense", "Brake Expense", "expense", "debit"),
    ("parts_inventory", "Parts Inventory", "asset", "debit"),
    ("depreciation_expense", "Depreciation Expense", "expense", "debit"),
    ("insurance_expense", "Insurance Expense", "expense", "debit"),
    ("overhead_allocation", "Overhead Allocation", "expense", "debit"),
    ("cash_shortage", "Cash Shortage", "expense", "debit"),
    ("cash_overage", "Cash Overage", "revenue", "credit"),
    ("payment_processing_fees", "Payment Processing Fees", "expense", "debit"),
]

ACTIVE_RESERVATION_STATES = ("held", "confirmed", "checked_in")


def booking_reference(reservation_id: str) -> str:
    """Short, human-friendly reference derived from a reservation ID (e.g. 08FD223C)."""
    body = str(reservation_id or "")
    if body.startswith("reservation-"):
        body = body[len("reservation-"):]
    return body.replace("-", "")[:8].upper()
SENSITIVE_ROLES = {"mechanic", "fleet_manager", "finance", "auditor", "admin"}
FINANCE_ROLES = {"finance", "auditor", "admin"}
MAINTENANCE_ROLES = {"mechanic", "fleet_manager", "finance", "auditor", "admin"}
CONDUCTOR_ROLES = {"conductor", "fleet_manager", "admin"}
VEHICLE_STATUSES = {"available", "in_service", "maintenance", "retired"}
STAFF_ROLES = {"conductor", "driver", "dispatcher", "mechanic", "fleet_manager", "finance", "auditor"}
STAFF_STATUSES = {"active", "on_leave", "inactive"}
EMPLOYMENT_TYPES = {"full_time", "part_time", "contract", "casual"}
ASSIGNMENT_TYPES = {"scheduled", "actual"}

CREW_POSITIONS = {"primary_conductor", "assistant_conductor", "primary_driver", "relief_driver", "dispatcher", "trainee"}
CREW_DUTY_ROLES = {"on_board", "standby", "relief"}
CREW_STATUSES = {"assigned", "checked_in", "on_duty", "checked_out", "released", "no_show"}
CERT_TYPES = {"driver_license", "conductor_certificate", "first_aid", "defensive_driving", "passenger_safety"}
CERT_STATUSES = {"active", "expired", "suspended", "revoked"}
AVAILABILITY_STATUSES = {"available", "on_duty", "on_leave", "unavailable"}

# Sandbox conditional duty limits (flag only, not enforced; production takes these from operator policy).
CREW_MAX_DUTY_HOURS = {"driver": 8.0, "conductor": 10.0, "default": 10.0}

NVR_STATUSES = {"online", "offline", "degraded", "maintenance", "retired"}
CAMERA_STATUSES = {"active", "offline", "maintenance", "retired"}
CAMERA_POSITIONS = {"doorway", "exit", "full", "narrow"}
CAMERA_DIRECTIONS = {"in", "out", "both"}
CAMERA_STREAM_TYPES = {"rtsp", "mjpeg", "hls"}

MAINTENANCE_PLAN_TYPES = {"oil_change", "service", "tire_rotation", "brake_inspection", "full_inspection"}
REMINDER_TYPES = {"oil_change", "service", "tire_rotation", "brake_inspection", "full_inspection"}
REMINDER_STATUSES = {"pending", "acknowledged", "completed", "overdue", "cancelled"}
BUS_TYPES = {"minibus", "standard", "coach", "double_decker", "electric", "hybrid"}

class Store:
    def __init__(self, db_path: str | os.PathLike[str] | None = None):
        self.db_path = str(db_path or os.getenv("BUS_FLEET_DB", "sandbox.db"))
        self._lock = threading.RLock()
        self._secret = os.getenv("BUS_FLEET_SANDBOX_TOKEN", "sandbox-only-qr-secret").encode("utf-8")
        self.init()

    # ---------- connection + event infrastructure ----------
    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=10, check_same_thread=False, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        try:
            yield conn
        finally:
            conn.close()

    def init(self) -> None:
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._lock, self.connect() as conn:
            conn.executescript(SCHEMA)
            # Additive sandbox migrations for disposable databases created by earlier prototype versions.
            def ensure_column(table: str, column: str, declaration: str) -> None:
                existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
                if column not in existing:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")

            ensure_column("scheduled_trips", "origin", "TEXT")
            ensure_column("scheduled_trips", "destination", "TEXT")
            ensure_column("scheduled_trips", "bus_type", "TEXT")
            ensure_column("scheduled_trips", "trip_code", "TEXT")
            ensure_column("scheduled_trips", "operator", "TEXT")
            ensure_column("scheduled_trips", "amenities_json", "TEXT NOT NULL DEFAULT '[]'")
            ensure_column("reservations", "pickup", "TEXT")
            ensure_column("reservations", "dropoff", "TEXT")
            ensure_column("reservations", "passenger_count", "INTEGER NOT NULL DEFAULT 1 CHECK(passenger_count >= 1)")
            ensure_column("staff", "employment_type", "TEXT NOT NULL DEFAULT 'full_time'")
            ensure_column("staff", "hire_date", "TEXT")
            ensure_column("staff", "base_depot", "TEXT")
            ensure_column("staff", "hourly_rate_minor", "INTEGER CHECK(hourly_rate_minor IS NULL OR hourly_rate_minor >= 0)")
            # Migrate trip_auto_detection: allow NULL trip_id (auto-detect happens before trip exists)
            try:
                ti = conn.execute("PRAGMA table_info(trip_auto_detection)").fetchall()
                if any(row["name"] == "trip_id" and row["notnull"] == 1 for row in ti):
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS trip_auto_detection_new (
                            detection_id TEXT PRIMARY KEY,
                            trip_id TEXT,
                            vehicle_id TEXT NOT NULL,
                            detection_type TEXT NOT NULL CHECK(detection_type IN ('trip_start', 'trip_end')),
                            trigger_reason TEXT NOT NULL,
                            geofence_id TEXT,
                            latitude REAL,
                            longitude REAL,
                            timestamp TEXT NOT NULL,
                            source TEXT NOT NULL DEFAULT 'system_auto',
                            confirmed INTEGER NOT NULL DEFAULT 0,
                            confirmed_by TEXT,
                            confirmed_at TEXT,
                            created_at TEXT NOT NULL
                        )
                        """
                    )
                    conn.execute(
                        """
                        INSERT INTO trip_auto_detection_new
                        SELECT detection_id,trip_id,vehicle_id,detection_type,trigger_reason,
                               geofence_id,latitude,longitude,timestamp,source,confirmed,
                               confirmed_by,confirmed_at,created_at
                        FROM trip_auto_detection
                        """
                    )
                    conn.execute("DROP TABLE trip_auto_detection")
                    conn.execute("ALTER TABLE trip_auto_detection_new RENAME TO trip_auto_detection")
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_auto_detect_trip ON trip_auto_detection(trip_id)")
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_auto_detect_vehicle ON trip_auto_detection(vehicle_id, timestamp)")
            except Exception:
                pass
            # Migrate nvr_cameras: make nvr_id nullable (camera can be standalone without an NVR).
            try:
                ti = conn.execute("PRAGMA table_info(nvr_cameras)").fetchall()
                if any(row["name"] == "nvr_id" and row["notnull"] == 1 for row in ti):
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS nvr_cameras_new (
                            camera_id TEXT PRIMARY KEY,
                            nvr_id TEXT REFERENCES nvrs(nvr_id),
                            vehicle_id TEXT NOT NULL REFERENCES vehicles(vehicle_id),
                            name TEXT NOT NULL,
                            position TEXT NOT NULL CHECK(position IN ('doorway','exit','full','narrow')),
                            direction TEXT NOT NULL CHECK(direction IN ('in','out','both')),
                            rtsp_url TEXT,
                            stream_type TEXT CHECK(stream_type IN ('rtsp','mjpeg','hls')),
                            resolution TEXT,
                            fps REAL CHECK(fps IS NULL OR fps >= 0),
                            analytics_enabled INTEGER NOT NULL DEFAULT 0,
                            confidence_threshold REAL CHECK(confidence_threshold IS NULL OR confidence_threshold >= 0 AND confidence_threshold <= 1),
                            status TEXT NOT NULL DEFAULT 'active',
                            last_frame_at TEXT,
                            health_status TEXT,
                            created_at TEXT NOT NULL,
                            updated_at TEXT NOT NULL
                        )
                        """
                    )
                    conn.execute(
                        """
                        INSERT INTO nvr_cameras_new
                        SELECT camera_id,nvr_id,vehicle_id,name,position,direction,rtsp_url,
                               stream_type,resolution,fps,analytics_enabled,confidence_threshold,
                               status,last_frame_at,health_status,created_at,updated_at
                        FROM nvr_cameras
                        """
                    )
                    conn.execute("DROP TABLE nvr_cameras")
                    conn.execute("ALTER TABLE nvr_cameras_new RENAME TO nvr_cameras")
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_camera_nvr ON nvr_cameras(nvr_id, status)")
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_camera_vehicle ON nvr_cameras(vehicle_id, status)")
                    conn.execute("CREATE INDEX IF NOT EXISTS idx_camera_status ON nvr_cameras(status)")
            except Exception:
                pass
            # Migrate checkpoint_schedules: add vehicle_id column if missing
            try:
                cs = conn.execute("PRAGMA table_info(checkpoint_schedules)").fetchall()
                if cs and not any(row["name"] == "vehicle_id" for row in cs):
                    conn.execute("ALTER TABLE checkpoint_schedules ADD COLUMN vehicle_id TEXT")
                    # Backfill vehicle_id from trips table
                    conn.execute(
                        """
                        UPDATE checkpoint_schedules
                        SET vehicle_id = (SELECT vehicle_id FROM trips WHERE trips.trip_id = checkpoint_schedules.trip_id)
                        WHERE vehicle_id IS NULL
                        """
                    )
            except Exception:
                pass
            # Migrate trips: add scheduled_trip_id link column if missing
            try:
                tr = conn.execute("PRAGMA table_info(trips)").fetchall()
                if tr and not any(row["name"] == "scheduled_trip_id" for row in tr):
                    conn.execute("ALTER TABLE trips ADD COLUMN scheduled_trip_id TEXT")
            except Exception:
                pass
            conn.execute("BEGIN")
            for account, name, account_type, normal_balance in SEED_ACCOUNTS:
                conn.execute(
                    "INSERT OR IGNORE INTO ledger_accounts(account,name,account_type,normal_balance) VALUES(?,?,?,?)",
                    (account, name, account_type, normal_balance),
                )
            conn.execute("INSERT OR IGNORE INTO accounting_periods(period,status) VALUES(strftime('%Y-%m','now'),'open')")
            conn.execute("COMMIT")

    def append_event(
        self,
        event_type: str,
        *,
        payload: dict[str, Any] | None = None,
        raw: dict[str, Any] | None = None,
        event_id: str | None = None,
        occurred_at: str | None = None,
        received_at: str | None = None,
        source: str = "sandbox",
        vehicle_id: str | None = None,
        trip_id: str | None = None,
        stopover_id: str | None = None,
        correlation_id: str | None = None,
        causation_id: str | None = None,
        actor_type: str = "system",
        actor_id: str = "sandbox",
        event_version: int = 1,
    ) -> tuple[bool, str]:
        event_id = event_id or new_id("event")
        timestamp = occurred_at or utc_now()
        received = received_at or utc_now()
        payload = payload or {}
        serialized_payload = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
        serialized_raw = json.dumps(raw or payload, sort_keys=True, separators=(",", ":"), default=str)
        with self._lock, self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO events(
                    event_id,event_type,event_version,occurred_at,received_at,source,
                    vehicle_id,trip_id,stopover_id,payload_json,raw_json,correlation_id,
                    causation_id,actor_type,actor_id,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    event_id,
                    event_type,
                    event_version,
                    timestamp,
                    received,
                    source,
                    vehicle_id,
                    trip_id,
                    stopover_id,
                    serialized_payload,
                    serialized_raw,
                    correlation_id,
                    causation_id,
                    actor_type,
                    actor_id,
                    utc_now(),
                ),
            )
            inserted = cursor.rowcount == 1
        return inserted, event_id

    def audit(
        self,
        event_type: str,
        *,
        actor: str = "sandbox",
        actor_role: str = "system",
        payload: dict[str, Any] | None = None,
        vehicle_id: str | None = None,
        trip_id: str | None = None,
        correlation_id: str | None = None,
        causation_id: str | None = None,
    ) -> None:
        self.append_event(
            event_type,
            payload={**(payload or {}), "actor_role": actor_role},
            source="audit",
            actor_type="user" if actor_role != "system" else "system",
            actor_id=actor,
            vehicle_id=vehicle_id,
            trip_id=trip_id,
            correlation_id=correlation_id,
            causation_id=causation_id,
        )

    def events(
        self,
        *,
        event_type: str | None = None,
        trip_id: str | None = None,
        vehicle_id: str | None = None,
        stopover_id: str | None = None,
        since: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM events WHERE 1=1"
        params: list[Any] = []
        if event_type:
            query += " AND event_type=?"
            params.append(event_type)
        if trip_id:
            query += " AND trip_id=?"
            params.append(trip_id)
        if vehicle_id:
            query += " AND vehicle_id=?"
            params.append(vehicle_id)
        if stopover_id:
            query += " AND stopover_id=?"
            params.append(stopover_id)
        if since:
            query += " AND occurred_at>=?"
            params.append(since)
        query += " ORDER BY occurred_at DESC LIMIT ?"
        params.append(min(max(limit, 1), 5000))
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [_event_dict(row) for row in rows]

    def mark_processed(self, consumer: str, event_id: str) -> bool:
        with self._lock, self.connect() as conn:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO processed_events(consumer,event_id,processed_at) VALUES(?,?,?)",
                (consumer, event_id, utc_now()),
            )
            return cursor.rowcount == 1

    # ---------- vehicles + tracking ----------
    def register_vehicle(
        self,
        *,
        bus_number: str,
        vehicle_id: str | None = None,
        plate_number: str | None = None,
        fleet_number: str | None = None,
        capacity: int = 30,
        vehicle_model: str | None = None,
        fuel_type: str | None = None,
        actor: str = "fleet-test",
    ) -> dict[str, Any]:
        if not bus_number.strip():
            raise ValueError("bus_number is required")
        require_non_negative(capacity, "capacity")
        vehicle_id = vehicle_id or new_id("vehicle")
        now = utc_now()
        normalized_bus = normalize_bus_number(bus_number)
        with self._lock, self.connect() as conn:
            conn.execute("BEGIN")
            conn.execute(
                """
                INSERT INTO vehicles(
                    vehicle_id,bus_number,bus_number_normalized,plate_number,fleet_number,
                    capacity,vehicle_model,fuel_type,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(bus_number_normalized) DO UPDATE SET
                    plate_number=COALESCE(excluded.plate_number,vehicles.plate_number),
                    fleet_number=COALESCE(excluded.fleet_number,vehicles.fleet_number),
                    capacity=excluded.capacity,
                    vehicle_model=COALESCE(excluded.vehicle_model,vehicles.vehicle_model),
                    fuel_type=COALESCE(excluded.fuel_type,vehicles.fuel_type),
                    updated_at=excluded.updated_at
                """,
                (
                    vehicle_id,
                    bus_number.strip(),
                    normalized_bus,
                    plate_number,
                    fleet_number,
                    capacity,
                    vehicle_model,
                    fuel_type,
                    now,
                    now,
                ),
            )
            existing = conn.execute("SELECT * FROM vehicles WHERE bus_number_normalized=?", (normalized_bus,)).fetchone()
            actual_vehicle_id = existing["vehicle_id"]
            aliases = [
                ("bus_number", bus_number),
                ("fleet_number", fleet_number or ""),
                ("plate_number", plate_number or ""),
                ("vehicle_number", bus_number),
            ]
            for kind, alias in aliases:
                if not alias.strip():
                    continue
                alias_normalized = normalize_bus_number(alias) if kind != "plate_number" else normalize_alias(alias)
                conn.execute(
                    """
                    INSERT OR IGNORE INTO vehicle_aliases(alias_id,vehicle_id,alias,alias_normalized,alias_kind)
                    VALUES(?,?,?,?,?)
                    """,
                    (new_id("alias"), actual_vehicle_id, alias, alias_normalized, kind),
                )
            conn.execute("COMMIT")
        result = self.get_vehicle(actual_vehicle_id)
        self.audit("vehicle.registered", actor=actor, payload=result, vehicle_id=actual_vehicle_id)
        return result

    def get_vehicle(self, vehicle_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM vehicles WHERE vehicle_id=?", (vehicle_id,)).fetchone()
        if not row:
            raise KeyError("vehicle not found")
        return dict(row)

    def list_vehicles(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM vehicles ORDER BY bus_number").fetchall()
        return [dict(row) for row in rows]

    def find_vehicle_by_number(self, bus_number: str) -> dict[str, Any] | None:
        normalized = normalize_bus_number(bus_number)
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM vehicles WHERE bus_number_normalized=?", (normalized,)).fetchone()
            if not row:
                alias = conn.execute(
                    """
                    SELECT v.* FROM vehicles v
                    JOIN vehicle_aliases a ON a.vehicle_id=v.vehicle_id
                    WHERE a.alias_normalized=? OR a.alias_normalized=?
                    LIMIT 1
                    """,
                    (normalized, normalize_alias(bus_number)),
                ).fetchone()
                row = alias
        return dict(row) if row else None

    def set_vehicle_status(self, vehicle_id: str, status: str, *, actor: str = "fleet-test") -> dict[str, Any]:
        if status not in VEHICLE_STATUSES:
            raise ValueError("invalid vehicle status")
        self.get_vehicle(vehicle_id)
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute("UPDATE vehicles SET status=?,updated_at=? WHERE vehicle_id=?", (status, now, vehicle_id))
        result = self.get_vehicle(vehicle_id)
        self.audit("vehicle.status", actor=actor, payload={"status": status}, vehicle_id=vehicle_id)
        return result

    # ---------- registry: staff ----------
    def register_staff(
        self,
        *,
        full_name: str,
        role: str = "conductor",
        employee_number: str | None = None,
        phone: str | None = None,
        license_number: str | None = None,
        status: str = "active",
        staff_id: str | None = None,
        employment_type: str = "full_time",
        hire_date: str | None = None,
        base_depot: str | None = None,
        hourly_rate_minor: int | None = None,
        actor: str = "fleet-test",
    ) -> dict[str, Any]:
        full_name = (full_name or "").strip()
        if not full_name:
            raise ValueError("full_name is required")
        if role not in STAFF_ROLES:
            raise ValueError("invalid staff role")
        if status not in STAFF_STATUSES:
            raise ValueError("invalid staff status")
        if employment_type not in EMPLOYMENT_TYPES:
            raise ValueError("invalid employment_type")
        if hire_date:
            parse_timestamp(hire_date)
        if hourly_rate_minor is not None and hourly_rate_minor < 0:
            raise ValueError("hourly_rate_minor cannot be negative")
        staff_id = staff_id or new_id("staff")
        employee_number = (employee_number or "").strip() or None
        normalized_employee = normalize_alias(employee_number) if employee_number else None
        now = utc_now()
        with self._lock, self.connect() as conn:
            if normalized_employee:
                existing = conn.execute(
                    "SELECT staff_id FROM staff WHERE employee_number_normalized=?", (normalized_employee,)
                ).fetchone()
                if existing:
                    raise RuntimeError("employee_number already exists")
            conn.execute(
                """
                INSERT INTO staff(
                    staff_id,full_name,employee_number,employee_number_normalized,role,
                    phone,license_number,status,employment_type,hire_date,base_depot,
                    hourly_rate_minor,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    staff_id,
                    full_name,
                    employee_number,
                    normalized_employee,
                    role,
                    phone,
                    license_number,
                    status,
                    employment_type,
                    hire_date,
                    base_depot,
                    hourly_rate_minor,
                    now,
                    now,
                ),
            )
        result = self.get_staff(staff_id)
        self.audit("staff.registered", actor=actor, payload=result)
        return result

    def get_staff(self, staff_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM staff WHERE staff_id=?", (staff_id,)).fetchone()
        if not row:
            raise KeyError("staff not found")
        return dict(row)

    def list_staff(self, *, role: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM staff WHERE 1=1"
        params: list[Any] = []
        if role:
            query += " AND role=?"
            params.append(role)
        if status:
            query += " AND status=?"
            params.append(status)
        query += " ORDER BY full_name"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def set_staff_status(self, staff_id: str, status: str, *, actor: str = "fleet-test") -> dict[str, Any]:
        if status not in STAFF_STATUSES:
            raise ValueError("invalid staff status")
        self.get_staff(staff_id)
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute("UPDATE staff SET status=?,updated_at=? WHERE staff_id=?", (status, now, staff_id))
        result = self.get_staff(staff_id)
        self.audit("staff.status_changed", actor=actor, payload={"status": status, "staff_id": staff_id})
        return result

    # ---------- registry: trip assignments ----------
    def create_assignment(
        self,
        *,
        trip_id: str,
        vehicle_id: str,
        conductor_id: str | None = None,
        driver_id: str | None = None,
        assignment_type: str = "scheduled",
        notes: str | None = None,
        assignment_id: str | None = None,
        actor: str = "dispatcher-test",
    ) -> dict[str, Any]:
        if not trip_id:
            raise ValueError("trip_id is required")
        if assignment_type not in ASSIGNMENT_TYPES:
            raise ValueError("invalid assignment_type")
        self.get_vehicle(vehicle_id)
        with self.connect() as conn:
            if assignment_type == "scheduled":
                scheduled = conn.execute("SELECT * FROM scheduled_trips WHERE trip_id=?", (trip_id,)).fetchone()
                if not scheduled:
                    raise KeyError("scheduled trip not found")
                if scheduled["vehicle_id"] and scheduled["vehicle_id"] != vehicle_id:
                    raise ValueError("vehicle does not match the scheduled trip")
            else:
                actual = conn.execute("SELECT * FROM trips WHERE trip_id=?", (trip_id,)).fetchone()
                if not actual:
                    raise KeyError("trip not found")
                if actual["vehicle_id"] != vehicle_id:
                    raise ValueError("vehicle does not match the trip")
        if conductor_id:
            conductor = self.get_staff(conductor_id)
            if conductor["role"] != "conductor":
                raise ValueError("conductor_id must reference staff with role conductor")
        if driver_id:
            driver = self.get_staff(driver_id)
            if driver["role"] != "driver":
                raise ValueError("driver_id must reference staff with role driver")
        assignment_id = assignment_id or new_id("assignment")
        now = utc_now()
        with self._lock, self.connect() as conn:
            active = conn.execute(
                "SELECT assignment_id FROM trip_assignments WHERE trip_id=? AND status IN ('assigned','active')",
                (trip_id,),
            ).fetchone()
            if active:
                raise RuntimeError("trip already has an active assignment")
            conn.execute(
                """
                INSERT INTO trip_assignments(
                    assignment_id,trip_id,vehicle_id,conductor_id,driver_id,assignment_type,
                    status,assigned_at,assigned_by,notes,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    assignment_id,
                    trip_id,
                    vehicle_id,
                    conductor_id,
                    driver_id,
                    assignment_type,
                    "assigned",
                    now,
                    actor,
                    notes,
                    now,
                    now,
                ),
            )
        result = self.get_assignment(assignment_id)
        self.audit(
            "trip.assignment_created",
            actor=actor,
            payload={k: result.get(k) for k in ("assignment_id", "trip_id", "conductor_id", "driver_id")},
            vehicle_id=vehicle_id,
        )
        return result

    def get_assignment(self, assignment_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(self._ASSIGNMENT_QUERY + " WHERE a.assignment_id=?", (assignment_id,)).fetchone()
        if not row:
            raise KeyError("assignment not found")
        return dict(row)

    def list_assignments(
        self, *, trip_id: str | None = None, vehicle_id: str | None = None, status: str | None = None
    ) -> list[dict[str, Any]]:
        query = self._ASSIGNMENT_QUERY + " WHERE 1=1"
        params: list[Any] = []
        if trip_id:
            query += " AND a.trip_id=?"
            params.append(trip_id)
        if vehicle_id:
            query += " AND a.vehicle_id=?"
            params.append(vehicle_id)
        if status:
            query += " AND a.status=?"
            params.append(status)
        query += " ORDER BY a.assigned_at DESC"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def release_assignment(self, assignment_id: str, *, actor: str = "dispatcher-test") -> dict[str, Any]:
        assignment = self.get_assignment(assignment_id)
        if assignment["status"] in {"released", "completed"}:
            raise RuntimeError("assignment is already closed")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                "UPDATE trip_assignments SET status='released',released_at=?,updated_at=? WHERE assignment_id=?",
                (now, now, assignment_id),
            )
        result = self.get_assignment(assignment_id)
        self.audit(
            "trip.assignment_released",
            actor=actor,
            payload={"assignment_id": assignment_id, "trip_id": result.get("trip_id")},
            vehicle_id=result.get("vehicle_id"),
        )
        return result

    # ---------- registry: staff certifications ----------
    def add_staff_certification(
        self,
        *,
        staff_id: str,
        cert_type: str,
        cert_number: str | None = None,
        issued_at: str | None = None,
        expires_at: str | None = None,
        issuing_authority: str | None = None,
        status: str = "active",
        notes: str | None = None,
        cert_id: str | None = None,
        actor: str = "fleet-test",
    ) -> dict[str, Any]:
        self.get_staff(staff_id)
        if cert_type not in CERT_TYPES:
            raise ValueError("invalid cert_type")
        if status not in CERT_STATUSES:
            raise ValueError("invalid certification status")
        if issued_at:
            parse_timestamp(issued_at)
        if expires_at:
            parse_timestamp(expires_at)
        cert_id = cert_id or new_id("cert")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO staff_certifications(
                    cert_id,staff_id,cert_type,cert_number,issued_at,expires_at,
                    issuing_authority,status,notes,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                """,
                (cert_id, staff_id, cert_type, cert_number, issued_at, expires_at,
                 issuing_authority, status, notes, now, now),
            )
        result = self.get_staff_certification(cert_id)
        self.audit(
            "staff.certification_added",
            actor=actor,
            payload={"cert_id": cert_id, "staff_id": staff_id, "cert_type": cert_type, "status": status},
        )
        return result

    def get_staff_certification(self, cert_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM staff_certifications WHERE cert_id=?", (cert_id,)).fetchone()
        if not row:
            raise KeyError("certification not found")
        return dict(row)

    def list_staff_certifications(
        self, *, staff_id: str | None = None, cert_type: str | None = None, status: str | None = None
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM staff_certifications WHERE 1=1"
        params: list[Any] = []
        if staff_id:
            query += " AND staff_id=?"
            params.append(staff_id)
        if cert_type:
            query += " AND cert_type=?"
            params.append(cert_type)
        if status:
            query += " AND status=?"
            params.append(status)
        query += " ORDER BY cert_type, expires_at"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def set_staff_certification_status(
        self, cert_id: str, status: str, *, actor: str = "fleet-test"
    ) -> dict[str, Any]:
        if status not in CERT_STATUSES:
            raise ValueError("invalid certification status")
        self.get_staff_certification(cert_id)
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute("UPDATE staff_certifications SET status=?,updated_at=? WHERE cert_id=?", (status, now, cert_id))
        result = self.get_staff_certification(cert_id)
        self.audit(
            "staff.certification_status_changed",
            actor=actor,
            payload={"cert_id": cert_id, "status": status},
        )
        return result

    # ---------- registry: trip crew ----------
    def assign_crew(
        self,
        *,
        trip_id: str,
        staff_id: str,
        position: str,
        duty_role: str = "on_board",
        duty_start: str | None = None,
        duty_end: str | None = None,
        notes: str | None = None,
        crew_id: str | None = None,
        actor: str = "dispatcher-test",
    ) -> dict[str, Any]:
        self.get_staff(staff_id)
        if position not in CREW_POSITIONS:
            raise ValueError("invalid crew position")
        if duty_role not in CREW_DUTY_ROLES:
            raise ValueError("invalid duty_role")
        if duty_start:
            parse_timestamp(duty_start)
        if duty_end:
            parse_timestamp(duty_end)
        crew_id = crew_id or new_id("crew")
        now = utc_now()
        # A crew assignment can reference either an actual trip or a scheduled trip.
        trip = None
        try:
            trip = self.get_trip(trip_id)
        except KeyError:
            with self.connect() as conn:
                row = conn.execute("SELECT * FROM scheduled_trips WHERE trip_id=?", (trip_id,)).fetchone()
            if not row:
                raise KeyError("trip not found")
            trip = dict(row)
        warnings = self._crew_overlap_warnings(staff_id, duty_start, duty_end, exclude_crew_id=None)
        cert_warnings = self._crew_certification_warnings(staff_id, position, trip_start=duty_start)
        duty_warnings = self._duty_hours_warnings(position, duty_start, duty_end)
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO trip_crew(
                    crew_id,trip_id,staff_id,position,duty_role,duty_start,duty_end,
                    status,notes,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                """,
                (crew_id, trip_id, staff_id, position, duty_role, duty_start, duty_end,
                 "assigned", notes, now, now),
            )
        result = self.get_trip_crew(crew_id)
        result["warnings"] = sorted(set(warnings + cert_warnings + duty_warnings))
        self.audit(
            "trip.crew_assigned",
            actor=actor,
            payload={"crew_id": crew_id, "trip_id": trip_id, "staff_id": staff_id, "position": position},
            vehicle_id=trip["vehicle_id"],
        )
        return result

    def get_trip_crew(self, crew_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(self._CREW_QUERY + " WHERE tc.crew_id=?", (crew_id,)).fetchone()
        if not row:
            raise KeyError("crew assignment not found")
        return dict(row)

    def list_trip_crew(
        self,
        *,
        trip_id: str | None = None,
        staff_id: str | None = None,
        position: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        query = self._CREW_QUERY + " WHERE 1=1"
        params: list[Any] = []
        if trip_id:
            query += " AND tc.trip_id=?"
            params.append(trip_id)
        if staff_id:
            query += " AND tc.staff_id=?"
            params.append(staff_id)
        if position:
            query += " AND tc.position=?"
            params.append(position)
        if status:
            query += " AND tc.status=?"
            params.append(status)
        query += " ORDER BY tc.created_at"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def update_trip_crew(
        self,
        crew_id: str,
        *,
        status: str | None = None,
        check_in_at: str | None = None,
        check_out_at: str | None = None,
        duty_start: str | None = None,
        duty_end: str | None = None,
        notes: str | None = None,
        actor: str = "dispatcher-test",
    ) -> dict[str, Any]:
        crew = self.get_trip_crew(crew_id)
        if status and status not in CREW_STATUSES:
            raise ValueError("invalid crew status")
        if check_in_at:
            parse_timestamp(check_in_at)
        if check_out_at:
            parse_timestamp(check_out_at)
        if duty_start:
            parse_timestamp(duty_start)
        if duty_end:
            parse_timestamp(duty_end)
        fields = []
        params: list[Any] = []
        if status is not None:
            fields.append("status=?"); params.append(status)
        if check_in_at is not None:
            fields.append("check_in_at=?"); params.append(check_in_at)
        if check_out_at is not None:
            fields.append("check_out_at=?"); params.append(check_out_at)
        if duty_start is not None:
            fields.append("duty_start=?"); params.append(duty_start)
        if duty_end is not None:
            fields.append("duty_end=?"); params.append(duty_end)
        if notes is not None:
            fields.append("notes=?"); params.append(notes)
        fields.append("updated_at=?"); params.append(utc_now())
        params.append(crew_id)
        with self._lock, self.connect() as conn:
            conn.execute(f"UPDATE trip_crew SET {', '.join(fields)} WHERE crew_id=?", params)
        result = self.get_trip_crew(crew_id)
        warnings: list[str] = []
        if status in {"checked_in", "on_duty"}:
            warnings += self._crew_overlap_warnings(
                crew["staff_id"], result.get("duty_start") or crew.get("duty_start"),
                result.get("duty_end") or crew.get("duty_end"), exclude_crew_id=crew_id
            )
            warnings += self._duty_hours_warnings(crew["position"], result.get("duty_start") or crew.get("duty_start"),
                                                  result.get("duty_end") or crew.get("duty_end"))
        self.audit(
            "trip.crew_updated",
            actor=actor,
            payload={"crew_id": crew_id, "trip_id": crew["trip_id"], "status": result.get("status")},
            vehicle_id=self._trip_vehicle_id(crew["trip_id"]),
        )
        result["warnings"] = sorted(set(warnings))
        return result

    def crew_check_in(self, crew_id: str, *, actor: str = "dispatcher-test") -> dict[str, Any]:
        return self.update_trip_crew(crew_id, status="checked_in", check_in_at=utc_now(), actor=actor)

    def crew_check_out(self, crew_id: str, *, actor: str = "dispatcher-test") -> dict[str, Any]:
        return self.update_trip_crew(crew_id, status="checked_out", check_out_at=utc_now(), actor=actor)

    def release_crew(self, crew_id: str, *, actor: str = "dispatcher-test") -> dict[str, Any]:
        crew = self.get_trip_crew(crew_id)
        if crew["status"] in {"released", "no_show"}:
            raise RuntimeError("crew assignment is already closed")
        return self.update_trip_crew(crew_id, status="released", check_out_at=utc_now(), actor=actor)

    # ---------- registry: crew availability ----------
    def create_crew_availability(
        self,
        *,
        staff_id: str,
        start_at: str,
        end_at: str,
        status: str = "available",
        trip_id: str | None = None,
        notes: str | None = None,
        availability_id: str | None = None,
        actor: str = "dispatcher-test",
    ) -> dict[str, Any]:
        self.get_staff(staff_id)
        if status not in AVAILABILITY_STATUSES:
            raise ValueError("invalid availability status")
        parse_timestamp(start_at)
        parse_timestamp(end_at)
        if parse_timestamp(end_at) <= parse_timestamp(start_at):
            raise ValueError("end_at must be after start_at")
        if trip_id:
            self.get_trip(trip_id)
        availability_id = availability_id or new_id("availability")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO crew_availability(
                    availability_id,staff_id,start_at,end_at,status,trip_id,notes,created_at
                ) VALUES(?,?,?,?,?,?,?,?)
                """,
                (availability_id, staff_id, start_at, end_at, status, trip_id, notes, now),
            )
        result = self.get_crew_availability(availability_id)
        self.audit(
            "crew.availability_created",
            actor=actor,
            payload={"availability_id": availability_id, "staff_id": staff_id, "status": status},
        )
        return result

    def get_crew_availability(self, availability_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM crew_availability WHERE availability_id=?", (availability_id,)).fetchone()
        if not row:
            raise KeyError("availability not found")
        return dict(row)

    def list_crew_availability(
        self, *, staff_id: str | None = None, status: str | None = None
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM crew_availability WHERE 1=1"
        params: list[Any] = []
        if staff_id:
            query += " AND staff_id=?"
            params.append(staff_id)
        if status:
            query += " AND status=?"
            params.append(status)
        query += " ORDER BY start_at"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    # ---------- registry: vehicle maintenance plans + reminders ----------
    def register_maintenance_plan(
        self,
        *,
        vehicle_id: str,
        bus_type: str,
        manufacturer: str | None = None,
        model: str | None = None,
        year: int | None = None,
        current_odometer_km: float | None = None,
        current_engine_hours: float | None = None,
        last_service_at: str | None = None,
        last_service_odometer_km: float | None = None,
        last_service_engine_hours: float | None = None,
        oil_change_interval_km: float | None = None,
        oil_change_interval_hours: float | None = None,
        oil_change_interval_days: int | None = None,
        service_interval_km: float | None = None,
        service_interval_days: int | None = None,
        tire_rotation_interval_km: float | None = None,
        brake_inspection_interval_km: float | None = None,
        notes: str | None = None,
        plan_id: str | None = None,
        actor: str = "fleet-test",
    ) -> dict[str, Any]:
        self.get_vehicle(vehicle_id)
        if bus_type not in BUS_TYPES:
            raise ValueError("invalid bus_type")
        if year is not None and year < 1900:
            raise ValueError("invalid year")
        if current_odometer_km is not None and current_odometer_km < 0:
            raise ValueError("current_odometer_km cannot be negative")
        if current_engine_hours is not None and current_engine_hours < 0:
            raise ValueError("current_engine_hours cannot be negative")
        if last_service_odometer_km is not None and last_service_odometer_km < 0:
            raise ValueError("last_service_odometer_km cannot be negative")
        if last_service_engine_hours is not None and last_service_engine_hours < 0:
            raise ValueError("last_service_engine_hours cannot be negative")
        if oil_change_interval_km is not None and oil_change_interval_km < 0:
            raise ValueError("oil_change_interval_km cannot be negative")
        if oil_change_interval_hours is not None and oil_change_interval_hours < 0:
            raise ValueError("oil_change_interval_hours cannot be negative")
        if oil_change_interval_days is not None and oil_change_interval_days < 0:
            raise ValueError("oil_change_interval_days cannot be negative")
        if service_interval_km is not None and service_interval_km < 0:
            raise ValueError("service_interval_km cannot be negative")
        if service_interval_days is not None and service_interval_days < 0:
            raise ValueError("service_interval_days cannot be negative")
        if tire_rotation_interval_km is not None and tire_rotation_interval_km < 0:
            raise ValueError("tire_rotation_interval_km cannot be negative")
        if brake_inspection_interval_km is not None and brake_inspection_interval_km < 0:
            raise ValueError("brake_inspection_interval_km cannot be negative")
        if last_service_at:
            parse_timestamp(last_service_at)
        plan_id = plan_id or new_id("plan")
        now = utc_now()
        # Compute due km based on current odometer + interval
        next_oil_change_due_km = None
        next_service_due_km = None
        next_tire_rotation_due_km = None
        next_brake_inspection_due_km = None
        if current_odometer_km is not None:
            if oil_change_interval_km is not None:
                next_oil_change_due_km = current_odometer_km + oil_change_interval_km
            if service_interval_km is not None:
                next_service_due_km = current_odometer_km + service_interval_km
            if tire_rotation_interval_km is not None:
                next_tire_rotation_due_km = current_odometer_km + tire_rotation_interval_km
            if brake_inspection_interval_km is not None:
                next_brake_inspection_due_km = current_odometer_km + brake_inspection_interval_km
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO vehicle_maintenance_plan(
                    plan_id,vehicle_id,bus_type,manufacturer,model,year,
                    current_odometer_km,current_engine_hours,
                    last_service_at,last_service_odometer_km,last_service_engine_hours,
                    oil_change_interval_km,oil_change_interval_hours,oil_change_interval_days,
                    service_interval_km,service_interval_days,
                    tire_rotation_interval_km,brake_inspection_interval_km,
                    next_oil_change_due_km,next_service_due_km,
                    next_tire_rotation_due_km,next_brake_inspection_due_km,
                    status,notes,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    plan_id, vehicle_id, bus_type, manufacturer, model, year,
                    current_odometer_km, current_engine_hours,
                    last_service_at, last_service_odometer_km, last_service_engine_hours,
                    oil_change_interval_km, oil_change_interval_hours, oil_change_interval_days,
                    service_interval_km, service_interval_days,
                    tire_rotation_interval_km, brake_inspection_interval_km,
                    next_oil_change_due_km, next_service_due_km,
                    next_tire_rotation_due_km, next_brake_inspection_due_km,
                    "active", notes, now, now,
                ),
            )
        result = self.get_maintenance_plan(plan_id)
        self.audit(
            "maintenance.plan_created",
            actor=actor,
            payload={"plan_id": plan_id, "vehicle_id": vehicle_id, "bus_type": bus_type},
            vehicle_id=vehicle_id,
        )
        return result

    def get_maintenance_plan(self, plan_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM vehicle_maintenance_plan WHERE plan_id=?", (plan_id,)).fetchone()
        if not row:
            raise KeyError("maintenance plan not found")
        return dict(row)

    def list_maintenance_plans(
        self, *, vehicle_id: str | None = None, status: str | None = None, bus_type: str | None = None
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM vehicle_maintenance_plan WHERE 1=1"
        params: list[Any] = []
        if vehicle_id:
            query += " AND vehicle_id=?"
            params.append(vehicle_id)
        if status:
            if status not in REMINDER_STATUSES:
                raise ValueError("invalid status")
            query += " AND status=?"
            params.append(status)
        if bus_type:
            if bus_type not in BUS_TYPES:
                raise ValueError("invalid bus_type")
            query += " AND bus_type=?"
            params.append(bus_type)
        query += " ORDER BY created_at DESC"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def update_maintenance_plan(
        self,
        plan_id: str,
        *,
        current_odometer_km: float | None = None,
        current_engine_hours: float | None = None,
        last_service_at: str | None = None,
        last_service_odometer_km: float | None = None,
        last_service_engine_hours: float | None = None,
        notes: str | None = None,
        actor: str = "fleet-test",
    ) -> dict[str, Any]:
        plan = self.get_maintenance_plan(plan_id)
        if last_service_at:
            parse_timestamp(last_service_at)
        if current_odometer_km is not None and current_odometer_km < 0:
            raise ValueError("current_odometer_km cannot be negative")
        if current_engine_hours is not None and current_engine_hours < 0:
            raise ValueError("current_engine_hours cannot be negative")
        if last_service_odometer_km is not None and last_service_odometer_km < 0:
            raise ValueError("last_service_odometer_km cannot be negative")
        if last_service_engine_hours is not None and last_service_engine_hours < 0:
            raise ValueError("last_service_engine_hours cannot be negative")
        fields = []
        params: list[Any] = []
        if current_odometer_km is not None:
            fields.append("current_odometer_km=?"); params.append(current_odometer_km)
        if current_engine_hours is not None:
            fields.append("current_engine_hours=?"); params.append(current_engine_hours)
        if last_service_at is not None:
            fields.append("last_service_at=?"); params.append(last_service_at)
        if last_service_odometer_km is not None:
            fields.append("last_service_odometer_km=?"); params.append(last_service_odometer_km)
        if last_service_engine_hours is not None:
            fields.append("last_service_engine_hours=?"); params.append(last_service_engine_hours)
        if notes is not None:
            fields.append("notes=?"); params.append(notes)
        fields.append("updated_at=?"); params.append(utc_now())
        params.append(plan_id)
        with self._lock, self.connect() as conn:
            conn.execute(f"UPDATE vehicle_maintenance_plan SET {', '.join(fields)} WHERE plan_id=?", params)
        result = self.get_maintenance_plan(plan_id)
        self.audit(
            "maintenance.plan_updated",
            actor=actor,
            payload={"plan_id": plan_id, "vehicle_id": plan["vehicle_id"]},
            vehicle_id=plan["vehicle_id"],
        )
        return result

    def create_service_reminder(
        self,
        *,
        vehicle_id: str,
        plan_id: str | None = None,
        reminder_type: str,
        description: str,
        due_odometer_km: float | None = None,
        due_date: str | None = None,
        current_odometer_km_at_creation: float | None = None,
        notes: str | None = None,
        reminder_id: str | None = None,
        actor: str = "fleet-test",
    ) -> dict[str, Any]:
        self.get_vehicle(vehicle_id)
        if reminder_type not in REMINDER_TYPES:
            raise ValueError("invalid reminder_type")
        if due_odometer_km is not None and due_odometer_km < 0:
            raise ValueError("due_odometer_km cannot be negative")
        if current_odometer_km_at_creation is not None and current_odometer_km_at_creation < 0:
            raise ValueError("current_odometer_km_at_creation cannot be negative")
        if due_date:
            parse_timestamp(due_date)
        if plan_id:
            self.get_maintenance_plan(plan_id)
        reminder_id = reminder_id or new_id("reminder")
        now = utc_now()
        km_remaining = None
        if due_odometer_km is not None and current_odometer_km_at_creation is not None:
            km_remaining = max(0.0, due_odometer_km - current_odometer_km_at_creation)
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO service_reminders(
                    reminder_id,vehicle_id,plan_id,reminder_type,description,
                    due_odometer_km,due_date,current_odometer_km_at_creation,
                    km_remaining,status,notes,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    reminder_id, vehicle_id, plan_id, reminder_type, description,
                    due_odometer_km, due_date, current_odometer_km_at_creation,
                    km_remaining, "pending", notes, now, now,
                ),
            )
        result = self.get_service_reminder(reminder_id)
        self.audit(
            "maintenance.reminder_created",
            actor=actor,
            payload={"reminder_id": reminder_id, "vehicle_id": vehicle_id, "reminder_type": reminder_type},
            vehicle_id=vehicle_id,
        )
        return result

    def get_service_reminder(self, reminder_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM service_reminders WHERE reminder_id=?", (reminder_id,)).fetchone()
        if not row:
            raise KeyError("reminder not found")
        return dict(row)

    def list_service_reminders(
        self,
        *,
        vehicle_id: str | None = None,
        status: str | None = None,
        reminder_type: str | None = None,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM service_reminders WHERE 1=1"
        params: list[Any] = []
        if vehicle_id:
            query += " AND vehicle_id=?"
            params.append(vehicle_id)
        if status:
            if status not in REMINDER_STATUSES:
                raise ValueError("invalid status")
            query += " AND status=?"
            params.append(status)
        if reminder_type:
            if reminder_type not in REMINDER_TYPES:
                raise ValueError("invalid reminder_type")
            query += " AND reminder_type=?"
            params.append(reminder_type)
        query += " ORDER BY due_odometer_km, due_date"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def update_service_reminder(
        self,
        reminder_id: str,
        *,
        status: str | None = None,
        acknowledged_by: str | None = None,
        completed_by: str | None = None,
        notes: str | None = None,
        actor: str = "fleet-test",
    ) -> dict[str, Any]:
        reminder = self.get_service_reminder(reminder_id)
        if status and status not in REMINDER_STATUSES:
            raise ValueError("invalid status")
        fields = []
        params: list[Any] = []
        if status is not None:
            fields.append("status=?"); params.append(status)
        if acknowledged_by is not None:
            fields.append("acknowledged_by=?"); params.append(acknowledged_by)
            fields.append("acknowledged_at=?"); params.append(utc_now())
        if completed_by is not None:
            fields.append("completed_by=?"); params.append(completed_by)
            fields.append("completed_at=?"); params.append(utc_now())
        if notes is not None:
            fields.append("notes=?"); params.append(notes)
        fields.append("updated_at=?"); params.append(utc_now())
        params.append(reminder_id)
        with self._lock, self.connect() as conn:
            conn.execute(f"UPDATE service_reminders SET {', '.join(fields)} WHERE reminder_id=?", params)
        result = self.get_service_reminder(reminder_id)
        self.audit(
            "maintenance.reminder_updated",
            actor=actor,
            payload={"reminder_id": reminder_id, "status": result.get("status")},
            vehicle_id=reminder["vehicle_id"],
        )
        return result

    # ---------- maintenance plan AI report builder ----------
    def build_maintenance_schedule_report(self, plan_id: str, currency: str = "PHP") -> dict[str, Any]:
        """Build a human-readable maintenance schedule report for a vehicle's plan.

        This is a conditional, AI-assisted projection: it recommends service
        intervals based on the onboarding log, but a qualified mechanic must
        review and approve before any work is ordered.
        """
        from .reporting import build_maintenance_schedule_report as _build

        plan = self.get_maintenance_plan(plan_id)
        return _build(plan, currency=currency)

    def register_nvr(
        self,
        *,
        name: str,
        vehicle_id: str | None = None,
        make: str | None = None,
        model: str | None = None,
        serial_number: str | None = None,
        ip_address: str | None = None,
        port: int | None = None,
        rtsp_port: int | None = None,
        onvif_port: int | None = None,
        storage_path: str | None = None,
        retention_days: int | None = None,
        storage_total_gb: float | None = None,
        storage_used_gb: float | None = None,
        status: str = "online",
        firmware_version: str | None = None,
        nvr_id: str | None = None,
        actor: str = "fleet-test",
    ) -> dict[str, Any]:
        name = (name or "").strip()
        if not name:
            raise ValueError("name is required")
        if status not in NVR_STATUSES:
            raise ValueError("invalid NVR status")
        if vehicle_id:
            self.get_vehicle(vehicle_id)
        if retention_days is not None and retention_days < 0:
            raise ValueError("retention_days cannot be negative")
        if storage_total_gb is not None and storage_total_gb < 0:
            raise ValueError("storage_total_gb cannot be negative")
        if storage_used_gb is not None and storage_used_gb < 0:
            raise ValueError("storage_used_gb cannot be negative")
        nvr_id = nvr_id or new_id("nvr")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO nvrs(
                    nvr_id,name,make,model,serial_number,ip_address,port,rtsp_port,onvif_port,
                    storage_path,retention_days,storage_total_gb,storage_used_gb,status,
                    vehicle_id,firmware_version,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    nvr_id, name, make, model, serial_number, ip_address, port, rtsp_port,
                    onvif_port, storage_path, retention_days, storage_total_gb, storage_used_gb,
                    status, vehicle_id, firmware_version, now, now,
                ),
            )
        result = self.get_nvr(nvr_id)
        self.audit(
            "nvr.registered",
            actor=actor,
            payload={"nvr_id": nvr_id, "name": name, "status": status, "vehicle_id": vehicle_id},
        )
        return result

    def get_nvr(self, nvr_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM nvrs WHERE nvr_id=?", (nvr_id,)).fetchone()
        if not row:
            raise KeyError("NVR not found")
        return dict(row)

    def list_nvrs(
        self, *, status: str | None = None, vehicle_id: str | None = None
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM nvrs WHERE 1=1"
        params: list[Any] = []
        if status:
            if status not in NVR_STATUSES:
                raise ValueError("invalid NVR status")
            query += " AND status=?"
            params.append(status)
        if vehicle_id:
            query += " AND vehicle_id=?"
            params.append(vehicle_id)
        query += " ORDER BY name"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def set_nvr_status(
        self, nvr_id: str, status: str, *, actor: str = "fleet-test"
    ) -> dict[str, Any]:
        if status not in NVR_STATUSES:
            raise ValueError("invalid NVR status")
        self.get_nvr(nvr_id)
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute("UPDATE nvrs SET status=?,updated_at=? WHERE nvr_id=?", (status, now, nvr_id))
        result = self.get_nvr(nvr_id)
        self.audit(
            "nvr.status_changed",
            actor=actor,
            payload={"nvr_id": nvr_id, "status": status},
        )
        return result

    def register_camera(
        self,
        *,
        nvr_id: str | None = None,
        vehicle_id: str,
        name: str,
        position: str,
        direction: str = "both",
        rtsp_url: str | None = None,
        stream_type: str | None = None,
        resolution: str | None = None,
        fps: float | None = None,
        analytics_enabled: bool = False,
        confidence_threshold: float | None = None,
        status: str = "active",
        camera_id: str | None = None,
        actor: str = "fleet-test",
    ) -> dict[str, Any]:
        if nvr_id:
            self.get_nvr(nvr_id)
        self.get_vehicle(vehicle_id)
        name = (name or "").strip()
        if not name:
            raise ValueError("name is required")
        if position not in CAMERA_POSITIONS:
            raise ValueError("invalid camera position")
        if direction not in CAMERA_DIRECTIONS:
            raise ValueError("invalid camera direction")
        if stream_type is not None and stream_type not in CAMERA_STREAM_TYPES:
            raise ValueError("invalid stream_type")
        if status not in CAMERA_STATUSES:
            raise ValueError("invalid camera status")
        if fps is not None and fps < 0:
            raise ValueError("fps cannot be negative")
        if confidence_threshold is not None and not (0 <= confidence_threshold <= 1):
            raise ValueError("confidence_threshold must be between 0 and 1")
        camera_id = camera_id or new_id("camera")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO nvr_cameras(
                    camera_id,nvr_id,vehicle_id,name,position,direction,rtsp_url,stream_type,
                    resolution,fps,analytics_enabled,confidence_threshold,status,
                    last_frame_at,health_status,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    camera_id, nvr_id, vehicle_id, name, position, direction, rtsp_url,
                    stream_type, resolution, fps, int(bool(analytics_enabled)),
                    confidence_threshold, status, None, None, now, now,
                ),
            )
        result = self.get_camera(camera_id)
        self.audit(
            "camera.registered",
            actor=actor,
            payload={"camera_id": camera_id, "nvr_id": nvr_id, "position": position, "status": status},
            vehicle_id=vehicle_id,
        )
        return result

    def get_camera(self, camera_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM nvr_cameras WHERE camera_id=?", (camera_id,)).fetchone()
        if not row:
            raise KeyError("camera not found")
        return dict(row)

    def list_cameras(
        self,
        *,
        nvr_id: str | None = None,
        vehicle_id: str | None = None,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM nvr_cameras WHERE 1=1"
        params: list[Any] = []
        if nvr_id:
            query += " AND nvr_id=?"
            params.append(nvr_id)
        if vehicle_id:
            query += " AND vehicle_id=?"
            params.append(vehicle_id)
        if status:
            if status not in CAMERA_STATUSES:
                raise ValueError("invalid camera status")
            query += " AND status=?"
            params.append(status)
        query += " ORDER BY name"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def set_camera_status(
        self, camera_id: str, status: str, *, actor: str = "fleet-test"
    ) -> dict[str, Any]:
        if status not in CAMERA_STATUSES:
            raise ValueError("invalid camera status")
        self.get_camera(camera_id)
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                "UPDATE nvr_cameras SET status=?,updated_at=? WHERE camera_id=?", (status, now, camera_id)
            )
        result = self.get_camera(camera_id)
        self.audit(
            "camera.status_changed",
            actor=actor,
            payload={"camera_id": camera_id, "status": status},
        )
        return result

    def record_cctv_headcount(
        self,
        *,
        trip_id: str,
        camera_id: str,
        vehicle_id: str,
        stopover_id: str | None = None,
        stop_sequence: int | None = None,
        stop_latitude: float | None = None,
        stop_longitude: float | None = None,
        boarding_count: int = 0,
        alighting_count: int = 0,
        timestamp: str | None = None,
        confidence: float | None = None,
        evidence_ids: list[str] | None = None,
        actor: str = "cctv-adapter",
    ) -> dict[str, Any]:
        """CCTV headcount adapter stub.

        Records an aggregate CCTV count into apc_counts with source='cctv' and the
        owning camera. Does not ingest video, RTSP/ONVIF streams, or any PII.
        """
        self.get_trip(trip_id)
        self.get_vehicle(vehicle_id)
        camera = self.get_camera(camera_id)
        if camera["status"] != "active":
            raise ValueError("camera is not active")
        require_non_negative(boarding_count, "boarding_count")
        require_non_negative(alighting_count, "alighting_count")
        if confidence is not None and not (0 <= confidence <= 1):
            raise ValueError("confidence must be between 0 and 1")
        if stopover_id:
            self.get_trip(trip_id)
        apc_count_id = new_id("apc")
        occurred_at = timestamp or utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO apc_counts(
                    apc_count_id,trip_id,vehicle_id,stopover_id,stop_sequence,
                    stop_latitude,stop_longitude,boarding_count,alighting_count,
                    timestamp,source,sensor_id,camera_id,confidence,evidence_json,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    apc_count_id, trip_id, vehicle_id, stopover_id, stop_sequence,
                    stop_latitude, stop_longitude, boarding_count, alighting_count,
                    occurred_at, "cctv", None, camera_id, confidence,
                    json.dumps(evidence_ids or []), occurred_at,
                ),
            )
        self.append_event(
            "cctv.headcount_recorded",
            payload={
                "apc_count_id": apc_count_id,
                "trip_id": trip_id,
                "camera_id": camera_id,
                "boarding_count": boarding_count,
                "alighting_count": alighting_count,
                "confidence": confidence,
                "source": "cctv",
            },
            source="cctv-adapter",
            vehicle_id=vehicle_id,
            trip_id=trip_id,
            stopover_id=stopover_id,
        )
        return {
            "apc_count_id": apc_count_id,
            "trip_id": trip_id,
            "camera_id": camera_id,
            "position": camera.get("position"),
            "direction": camera.get("direction"),
            "boarding_count": boarding_count,
            "alighting_count": alighting_count,
            "confidence": confidence,
            "source": "cctv",
            "timestamp": occurred_at,
            "conditional": True,
            "note": "Aggregate CCTV count only; corroborating source, not verified headcount.",
        }

    # ---------- crew validation helpers ----------
    def _trip_vehicle_id(self, trip_id: str) -> str | None:
        try:
            return self.get_trip(trip_id)["vehicle_id"]
        except KeyError:
            with self.connect() as conn:
                row = conn.execute("SELECT vehicle_id FROM scheduled_trips WHERE trip_id=?", (trip_id,)).fetchone()
            return row["vehicle_id"] if row else None

    _CREW_QUERY = """
        SELECT tc.*, s.full_name AS staff_name, s.employee_number AS staff_employee_number,
               s.role AS staff_role, t.route_name, t.status AS trip_status,
               v.bus_number, v.plate_number
        FROM trip_crew tc
        LEFT JOIN staff s ON s.staff_id=tc.staff_id
        LEFT JOIN trips t ON t.trip_id=tc.trip_id
        LEFT JOIN vehicles v ON v.vehicle_id=t.vehicle_id
    """

    def _crew_overlap_warnings(
        self, staff_id: str, duty_start: str | None, duty_end: str | None, *, exclude_crew_id: str | None
    ) -> list[str]:
        """Flag when a staff member is already on duty for an overlapping window.

        Sandbox: conditional warning only; hard concurrency control is deferred to production.
        """
        if not duty_start or not duty_end:
            return []
        start = parse_timestamp(duty_start)
        end = parse_timestamp(duty_end)
        warnings: list[str] = []
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT tc.crew_id, tc.trip_id, tc.position, tc.duty_start, tc.duty_end, tc.status,
                       t.route_name
                FROM trip_crew tc
                LEFT JOIN trips t ON t.trip_id=tc.trip_id
                WHERE tc.staff_id=? AND tc.status IN ('assigned','checked_in','on_duty')
                """,
                (staff_id,),
            ).fetchall()
            for row in rows:
                if exclude_crew_id and row["crew_id"] == exclude_crew_id:
                    continue
                if not row["duty_start"] or not row["duty_end"]:
                    continue
                o_start = parse_timestamp(row["duty_start"])
                o_end = parse_timestamp(row["duty_end"])
                if start < o_end and end > o_start:
                    warnings.append(
                        f"staff double-booked: already {row['position']} on trip {row['trip_id']} "
                        f"({row['route_name'] or 'Unnamed route'}) during overlapping duty window"
                    )
        return warnings

    def _crew_certification_warnings(self, staff_id: str, position: str, *, trip_start: str | None) -> list[str]:
        """Flag missing/expired certification relevant to the crew position."""
        if not trip_start:
            return []
        start = parse_timestamp(trip_start)
        warnings: list[str] = []
        required: dict[str, str] = {
            "primary_driver": "driver_license",
            "relief_driver": "driver_license",
            "primary_conductor": "conductor_certificate",
            "assistant_conductor": "conductor_certificate",
        }
        cert_type = required.get(position)
        if not cert_type:
            return []
        certs = self.list_staff_certifications(staff_id=staff_id, cert_type=cert_type, status="active")
        valid = [c for c in certs if c.get("expires_at") and parse_timestamp(c["expires_at"]) > start]
        if not certs:
            warnings.append(f"no active {cert_type} on file for staff member")
        elif not valid:
            warnings.append(f"{cert_type} expired or not valid at trip start")
        return warnings

    def _duty_hours_warnings(self, position: str, duty_start: str | None, duty_end: str | None) -> list[str]:
        """Flag planned duty hours beyond the sandbox conditional limit."""
        if not duty_start or not duty_end:
            return []
        start = parse_timestamp(duty_start)
        end = parse_timestamp(duty_end)
        hours = (end - start).total_seconds() / 3600.0
        role_key = "driver" if "driver" in position else ("conductor" if "conductor" in position else "default")
        limit = CREW_MAX_DUTY_HOURS.get(role_key, CREW_MAX_DUTY_HOURS["default"])
        if hours > limit:
            warnings: list[str] = [f"planned duty {hours:.1f} h exceeds conditional {limit:.0f} h limit for {role_key}"]
            return warnings
        return []

    _ASSIGNMENT_QUERY = """
        SELECT a.*, v.bus_number, v.plate_number, v.fleet_number,
               c.full_name AS conductor_name, c.employee_number AS conductor_employee_number,
               d.full_name AS driver_name, d.employee_number AS driver_employee_number,
               s.origin AS scheduled_origin, s.destination AS scheduled_destination,
               s.scheduled_start AS scheduled_trip_start
        FROM trip_assignments a
        LEFT JOIN vehicles v ON v.vehicle_id=a.vehicle_id
        LEFT JOIN staff c ON c.staff_id=a.conductor_id
        LEFT JOIN staff d ON d.staff_id=a.driver_id
        LEFT JOIN scheduled_trips s ON s.trip_id=a.trip_id
    """

    # ---------- bus devices (onboard computer + conductor PDA) ----------

    BUS_DEVICE_ROLES = ("onboard_computer", "conductor_pda")

    def register_bus_device(
        self,
        *,
        device_id: str | None = None,
        vehicle_id: str,
        role: str,
        label: str | None = None,
        printer_model: str | None = None,
        firmware_version: str | None = None,
    ) -> dict[str, Any]:
        """Provision one fixed onboard computer OR conductor PDA per vehicle.

        Exactly one active device per (vehicle, role) is enforced by a
        partial unique index; registering a replacement revokes the old one.
        """
        if role not in self.BUS_DEVICE_ROLES:
            raise ValueError("role must be onboard_computer or conductor_pda")
        self.get_vehicle(vehicle_id)
        device_id = device_id or new_id("device")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                conn.execute(
                    "UPDATE bus_devices SET status='revoked',updated_at=? WHERE vehicle_id=? AND role=? AND status='active' AND device_id<>?",
                    (now, vehicle_id, role, device_id),
                )
                existing = conn.execute("SELECT device_id FROM bus_devices WHERE device_id=?", (device_id,)).fetchone()
                if existing:
                    conn.execute(
                        "UPDATE bus_devices SET vehicle_id=?,role=?,label=?,printer_model=?,firmware_version=?,status='active',provisioned_at=?,updated_at=? WHERE device_id=?",
                        (vehicle_id, role, label, printer_model, firmware_version, now, now, device_id),
                    )
                else:
                    conn.execute(
                        "INSERT INTO bus_devices(device_id,vehicle_id,role,label,printer_model,firmware_version,status,provisioned_at,created_at,updated_at) VALUES(?,?,?,?,?,?,'active',?,?,?)",
                        (device_id, vehicle_id, role, label, printer_model, firmware_version, now, now, now),
                    )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return self.get_bus_device(device_id)

    def get_bus_device(self, device_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM bus_devices WHERE device_id=?", (device_id,)).fetchone()
        return dict(row) if row else None

    def list_bus_devices(self, *, vehicle_id: str | None = None, role: str | None = None) -> list[dict[str, Any]]:
        clauses, params = [], []
        if vehicle_id:
            clauses.append("vehicle_id=?"); params.append(vehicle_id)
        if role:
            clauses.append("role=?"); params.append(role)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.connect() as conn:
            rows = conn.execute(f"SELECT * FROM bus_devices{where} ORDER BY provisioned_at DESC", params).fetchall()
        return [dict(r) for r in rows]

    def touch_bus_device(self, device_id: str, *, battery_percent: float | None = None,
                         temperature_c: float | None = None, network_type: str | None = None,
                         at: str | None = None) -> dict[str, Any] | None:
        now = at or utc_now()
        with self._lock, self.connect() as conn:
            cursor = conn.execute(
                """
                UPDATE bus_devices SET last_seen_at=?,
                    last_battery_percent=COALESCE(?,last_battery_percent),
                    last_temperature_c=COALESCE(?,last_temperature_c),
                    last_network_type=COALESCE(?,last_network_type),
                    updated_at=?
                WHERE device_id=? AND status='active'
                """,
                (now, battery_percent, temperature_c, network_type, now, device_id),
            )
            changed = cursor.rowcount == 1
        return self.get_bus_device(device_id) if changed else None

    def revoke_bus_device(self, device_id: str) -> dict[str, Any] | None:
        now = utc_now()
        with self._lock, self.connect() as conn:
            cursor = conn.execute("UPDATE bus_devices SET status='revoked',updated_at=? WHERE device_id=?", (now, device_id))
            changed = cursor.rowcount == 1
        return self.get_bus_device(device_id) if changed else None

    CONDUCTOR_NEAR_BUS_M = 1000.0

    def record_conductor_location(
        self,
        *,
        vehicle_id: str,
        device_id: str,
        latitude: float,
        longitude: float,
        timestamp: str | None = None,
        received_at: str | None = None,
        event_id: str | None = None,
        trip_id: str | None = None,
        accuracy_meters: float | None = None,
        speed_meters_per_second: float | None = None,
        heading_degrees: float | None = None,
        odometer: float | None = None,  # accepted for payload parity; not a vehicle reading from a PDA
        sequence: int | None = None,
        source: str = "conductor_pda",
        raw: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Record a conductor PDA's own position (ADR-0018 exception).

        Stored separately from vehicle telemetry: this never updates
        vehicle_current_location and never moves the bus marker. Proximity
        to the bus's last recorded fix is computed at ingest so admin can
        spot a PDA that is far from its bus (misplaced/lost).
        """
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError("invalid latitude/longitude")
        device = self.get_bus_device(device_id)
        if device is None:
            raise ValueError("unknown_device")
        if device["status"] != "active":
            raise ValueError("device_revoked")
        if device["role"] != "conductor_pda":
            raise ValueError("device_role_mismatch: only a conductor PDA posts conductor locations")
        if device["vehicle_id"] != vehicle_id:
            raise ValueError("device_vehicle_mismatch")

        from .routemap import haversine_m

        event_id = event_id or new_id("conductor-location")
        occurred_at = timestamp or utc_now()
        received_at = received_at or utc_now()
        parse_timestamp(occurred_at)

        with self.connect() as conn:
            bus = conn.execute(
                "SELECT latitude, longitude, timestamp FROM vehicle_current_location WHERE vehicle_id=?",
                (vehicle_id,),
            ).fetchone()
        if bus is None:
            proximity_status, distance_m, bus_at = "bus_location_not_recorded", None, None
        else:
            distance_m = round(haversine_m(latitude, longitude, bus["latitude"], bus["longitude"]), 1)
            proximity_status = "near_bus" if distance_m <= self.CONDUCTOR_NEAR_BUS_M else "far_from_bus"
            bus_at = bus["timestamp"]

        with self._lock, self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO conductor_device_locations(
                    event_id,device_id,vehicle_id,trip_id,latitude,longitude,accuracy_meters,
                    speed_meters_per_second,heading_degrees,sequence,timestamp,received_at,
                    proximity_status,distance_to_bus_m,bus_recorded_at,source,raw_json,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (event_id, device_id, vehicle_id, trip_id, latitude, longitude, accuracy_meters,
                 speed_meters_per_second, heading_degrees, sequence, occurred_at, received_at,
                 proximity_status, distance_m, bus_at, source, json.dumps(raw or {}, default=str), utc_now()),
            )
            inserted = cursor.rowcount == 1
        if inserted:
            self.append_event(
                "conductor_device.location",
                payload={
                    "latitude": latitude, "longitude": longitude,
                    "accuracy_meters": accuracy_meters,
                    "proximity_status": proximity_status,
                    "distance_to_bus_m": distance_m,
                },
                raw=raw, event_id=event_id, occurred_at=occurred_at,
                received_at=received_at, source=source, vehicle_id=vehicle_id,
                trip_id=trip_id, actor_type="device", actor_id=device_id,
            )
            self.touch_bus_device(device_id, at=received_at)
        return {
            "inserted": inserted,
            "event_id": event_id,
            "duplicate": not inserted,
            "device_id": device_id,
            "device_role": "conductor_pda",
            "position_kind": "conductor",
            "vehicle_id": vehicle_id,
            "proximity_status": proximity_status,
            "distance_to_bus_m": distance_m,
            "bus_location_recorded_at": bus_at,
        }

    def latest_conductor_location(self, device_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM conductor_device_locations WHERE device_id=? ORDER BY timestamp DESC LIMIT 1",
                (device_id,),
            ).fetchone()
        return dict(row) if row else None

    def latest_conductor_locations(self, *, vehicle_id: str | None = None) -> list[dict[str, Any]]:
        """Latest fix per active conductor PDA (admin lost-device view)."""
        devices = self.list_bus_devices(vehicle_id=vehicle_id, role="conductor_pda")
        out = []
        for device in devices:
            if device["status"] != "active":
                continue
            fix = self.latest_conductor_location(device["device_id"])
            out.append({"device": device, "latest_location": fix})
        return out

    def record_location(
        self,
        *,
        vehicle_id: str,
        latitude: float,
        longitude: float,
        timestamp: str | None = None,
        received_at: str | None = None,
        event_id: str | None = None,
        trip_id: str | None = None,
        accuracy_meters: float | None = None,
        speed_meters_per_second: float | None = None,
        heading_degrees: float | None = None,
        odometer: float | None = None,
        sequence: int | None = None,
        source: str = "android_phone",
        device_id: str | None = None,
        raw: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError("invalid latitude/longitude")
        if device_id:
            # Two-device separation: only the fixed onboard computer may
            # stream vehicle GPS. A registered conductor PDA (or a device
            # bound to another vehicle) is rejected. Unregistered devices
            # are tolerated in the sandbox (marked via source) until
            # production device auth lands.
            device = self.get_bus_device(device_id)
            if device is not None:
                if device["status"] != "active":
                    raise ValueError("device_revoked")
                if device["role"] != "onboard_computer":
                    raise ValueError("device_role_mismatch: conductor PDA cannot stream GPS")
                if device["vehicle_id"] != vehicle_id:
                    raise ValueError("device_vehicle_mismatch")
        if accuracy_meters is not None and accuracy_meters < 0:
            raise ValueError("accuracy_meters cannot be negative")
        if odometer is not None and odometer < 0:
            raise ValueError("odometer cannot be negative")
        event_id = event_id or new_id("location")
        occurred_at = timestamp or utc_now()
        received_at = received_at or utc_now()
        parse_timestamp(occurred_at)
        source_timestamp = occurred_at

        with self._lock, self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO location_events(
                    event_id,vehicle_id,trip_id,timestamp,received_at,latitude,longitude,
                    accuracy_meters,speed_meters_per_second,heading_degrees,odometer,sequence,
                    source,device_id,raw_json,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    event_id,
                    vehicle_id,
                    trip_id,
                    occurred_at,
                    received_at,
                    latitude,
                    longitude,
                    accuracy_meters,
                    speed_meters_per_second,
                    heading_degrees,
                    odometer,
                    sequence,
                    source,
                    device_id,
                    json.dumps(raw or {}, default=str),
                    utc_now(),
                ),
            )
            inserted = cursor.rowcount == 1
            if inserted:
                current = conn.execute("SELECT source_timestamp FROM vehicle_current_location WHERE vehicle_id=?", (vehicle_id,)).fetchone()
                should_update = current is None or parse_timestamp(occurred_at) >= parse_timestamp(current["source_timestamp"])
                if should_update:
                    conn.execute(
                        """
                        INSERT INTO vehicle_current_location(
                            vehicle_id,trip_id,timestamp,received_at,latitude,longitude,accuracy_meters,
                            speed_meters_per_second,heading_degrees,odometer,source,source_timestamp,updated_at
                        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                        ON CONFLICT(vehicle_id) DO UPDATE SET
                            trip_id=excluded.trip_id,timestamp=excluded.timestamp,received_at=excluded.received_at,
                            latitude=excluded.latitude,longitude=excluded.longitude,accuracy_meters=excluded.accuracy_meters,
                            speed_meters_per_second=excluded.speed_meters_per_second,heading_degrees=excluded.heading_degrees,
                            odometer=excluded.odometer,source=excluded.source,source_timestamp=excluded.source_timestamp,
                            updated_at=excluded.updated_at
                        """,
                        (
                            vehicle_id,
                            trip_id,
                            occurred_at,
                            received_at,
                            latitude,
                            longitude,
                            accuracy_meters,
                            speed_meters_per_second,
                            heading_degrees,
                            odometer,
                            source,
                            source_timestamp,
                            utc_now(),
                        ),
                    )

        if inserted:
            self.append_event(
                "vehicle.location",
                payload={
                    "latitude": latitude,
                    "longitude": longitude,
                    "accuracy_meters": accuracy_meters,
                    "speed_meters_per_second": speed_meters_per_second,
                    "heading_degrees": heading_degrees,
                    "odometer": odometer,
                    "sequence": sequence,
                },
                raw=raw,
                event_id=event_id,
                occurred_at=occurred_at,
                received_at=received_at,
                source=source,
                vehicle_id=vehicle_id,
                trip_id=trip_id,
                actor_type="device",
                actor_id=device_id or source,
            )
            if device_id:
                self.touch_bus_device(device_id, at=received_at)
        return inserted, event_id

    def vehicle_location_by_number(self, bus_number: str, *, stale_after_seconds: int = 60) -> dict[str, Any]:
        vehicle = self.find_vehicle_by_number(bus_number)
        query_value = bus_number
        if not vehicle:
            return {
                "query": query_value,
                "tracking_status": "not_found",
                "measured": False,
                "unknowns": ["vehicle_not_found"],
            }
        return self.vehicle_location(vehicle["vehicle_id"], stale_after_seconds=stale_after_seconds, query=query_value)

    def vehicle_location(self, vehicle_id: str, *, stale_after_seconds: int = 60, query: str | None = None) -> dict[str, Any]:
        vehicle = self.get_vehicle(vehicle_id)
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM vehicle_current_location WHERE vehicle_id=?", (vehicle_id,)).fetchone()
            active_trip = conn.execute(
                "SELECT * FROM trips WHERE vehicle_id=? AND status='active' ORDER BY started_at DESC LIMIT 1",
                (vehicle_id,),
            ).fetchone()
        base = {
            "query": query or vehicle["bus_number"],
            "vehicle_id": vehicle_id,
            "bus_number": vehicle["bus_number"],
            "fleet_number": vehicle.get("fleet_number"),
            "plate_number": vehicle.get("plate_number"),
            "vehicle_status": vehicle["status"],
            "trip_id": active_trip["trip_id"] if active_trip else None,
            "conductor_id": active_trip["conductor_id"] if active_trip else None,
            "route": active_trip["route_name"] if active_trip else None,
            "source": None,
            "accuracy_meters": None,
            "speed_meters_per_second": None,
            "heading_degrees": None,
            "occupancy": None,
            "measured": False,
        }
        if not row:
            return {**base, "tracking_status": "no_live_data", "unknowns": ["location", "last_updated", "trip"]}
        last_updated = parse_timestamp(row["source_timestamp"])
        stale_seconds = max(0, int((datetime.now(timezone.utc) - last_updated).total_seconds()))
        stale = stale_seconds > stale_after_seconds
        tracking_status = "stale" if stale else ("on_trip" if active_trip else "idle")
        return {
            **base,
            "tracking_status": tracking_status,
            "location": {"latitude": row["latitude"], "longitude": row["longitude"]},
            "last_updated": row["source_timestamp"],
            "received_at": row["received_at"],
            "last_update_age_seconds": stale_seconds,
            "stale": stale,
            "stale_after_seconds": stale_after_seconds,
            "source": row["source"],
            "accuracy_meters": row["accuracy_meters"],
            "speed_meters_per_second": row["speed_meters_per_second"],
            "heading_degrees": row["heading_degrees"],
            "odometer": row["odometer"],
            "measured": True,
            "value_type": "measured_gps_with_staleness; location accuracy not guaranteed",
            "unknowns": [],
        }

    def prune_location_events(self, *, source: str, before: str) -> int:
        """Delete old synthetic/demo location rows. Audit events stay append-only."""
        with self._lock, self.connect() as conn:
            cursor = conn.execute(
                "DELETE FROM location_events WHERE source=? AND timestamp < ?",
                (source, before),
            )
        return int(cursor.rowcount or 0)

    def location_history(self, vehicle_id: str, *, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM location_events WHERE vehicle_id=? ORDER BY timestamp DESC LIMIT ?",
                (vehicle_id, min(max(limit, 1), 5000)),
            ).fetchall()
        return [dict(row) for row in rows]

    def trip_location_history(self, trip_id: str, *, limit: int = 1000) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM location_events WHERE trip_id=? ORDER BY timestamp LIMIT ?",
                (trip_id, min(max(limit, 1), 5000)),
            ).fetchall()
        return [dict(row) for row in rows]

    # ---------- provincial trip + stopover ----------
    def start_trip(
        self,
        *,
        vehicle_id: str,
        conductor_id: str = "conductor-test",
        driver_id: str | None = None,
        route_name: str | None = None,
        province: str | None = None,
        trip_id: str | None = None,
        scheduled_trip_id: str | None = None,
        occupancy_start: int = 0,
        odometer_start: float | None = None,
        actor: str = "conductor-test",
    ) -> dict[str, Any]:
        self.get_vehicle(vehicle_id)
        require_non_negative(occupancy_start, "occupancy_start")
        scheduled = None
        if scheduled_trip_id:
            with self.connect() as conn:
                row = conn.execute("SELECT * FROM scheduled_trips WHERE trip_id=?", (scheduled_trip_id,)).fetchone()
            if not row:
                raise KeyError("scheduled trip not found")
            scheduled = dict(row)
            route_name = route_name or scheduled.get("route_name")
        trip_id = trip_id or new_id("trip")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO trips(
                    trip_id,vehicle_id,conductor_id,driver_id,route_name,province,started_at,
                    scheduled_start_at,scheduled_trip_id,status,occupancy_start,odometer_start,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (trip_id, vehicle_id, conductor_id, driver_id, route_name, province, now,
                 scheduled.get("scheduled_start") if scheduled else None, scheduled_trip_id,
                 "active", occupancy_start, odometer_start, now, now),
            )
            conn.execute("UPDATE vehicles SET status='in_service',updated_at=? WHERE vehicle_id=?", (now, vehicle_id))
        self.audit("trip.started", actor=actor, payload={"conductor_id": conductor_id, "route_name": route_name, "scheduled_trip_id": scheduled_trip_id}, vehicle_id=vehicle_id, trip_id=trip_id)
        return self.get_trip(trip_id)

    def get_trip(self, trip_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM trips WHERE trip_id=?", (trip_id,)).fetchone()
        if not row:
            raise KeyError("trip not found")
        return dict(row)

    def list_trips(self, *, vehicle_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM trips WHERE 1=1"
        params: list[Any] = []
        if vehicle_id:
            query += " AND vehicle_id=?"
            params.append(vehicle_id)
        if status:
            query += " AND status=?"
            params.append(status)
        query += " ORDER BY started_at DESC"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def end_trip(
        self,
        trip_id: str,
        *,
        occupancy_end: int | None = None,
        odometer_end: float | None = None,
        actor: str = "conductor-test",
    ) -> dict[str, Any]:
        trip = self.get_trip(trip_id)
        if occupancy_end is not None:
            require_non_negative(occupancy_end, "occupancy_end")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                "UPDATE trips SET ended_at=?,status='completed',occupancy_end=?,odometer_end=?,updated_at=? WHERE trip_id=?",
                (now, occupancy_end, odometer_end, now, trip_id),
            )
            conn.execute("UPDATE vehicles SET status='available',updated_at=? WHERE vehicle_id=?", (now, trip["vehicle_id"]))
        self.audit("trip.completed", actor=actor, payload={"occupancy_end": occupancy_end, "odometer_end": odometer_end}, vehicle_id=trip["vehicle_id"], trip_id=trip_id)
        return self.get_trip(trip_id)

    # ---------- conductor checkpoint (Phase 0) ----------
    def add_occupancy_checkpoint(
        self,
        trip_id: str,
        *,
        total_onboard: int,
        checkpoint_name: str = "conductor_triggered_midpoint",
        latitude: float | None = None,
        longitude: float | None = None,
        accuracy_meters: float | None = None,
        evidence_ids: list[str] | None = None,
        actor: str = "conductor-test",
    ) -> dict[str, Any]:
        trip = self.get_trip(trip_id)
        require_non_negative(total_onboard, "total_onboard")
        if latitude is not None and not (-90 <= latitude <= 90):
            raise ValueError("invalid latitude")
        if longitude is not None and not (-180 <= longitude <= 180):
            raise ValueError("invalid longitude")
        checkpoint_id = new_id("checkpoint")
        now = utc_now()
        # Get current GPS location if available
        vehicle_id = trip["vehicle_id"]
        with self.connect() as conn:
            gps = conn.execute(
                "SELECT * FROM vehicle_current_location WHERE vehicle_id=? ORDER BY updated_at DESC LIMIT 1",
                (vehicle_id,),
            ).fetchone()
        lat = latitude
        lon = longitude
        acc = accuracy_meters
        source = "conductor"
        confidence = None
        unknowns: list[str] = []
        source_disagreement: list[str] = []
        if gps:
            if lat is None:
                lat = gps["latitude"]
                unknowns.append("latitude")
                source = "gps"
            if lon is None:
                lon = gps["longitude"]
                unknowns.append("longitude")
                source = "gps"
            if acc is None:
                acc = gps["accuracy_meters"] if gps["accuracy_meters"] is not None else None
                unknowns.append("accuracy_meters")
            confidence = 0.7 if acc is not None and acc <= 30 else 0.4
        else:
            unknowns.extend(["latitude", "longitude", "accuracy_meters"])
            confidence = 0.0
        # Build projected occupancy from prior stopovers
        stopovers = self.list_stopovers(trip_id)
        projected_onboard = None
        boarding_total = 0
        alighting_total = 0
        for s in stopovers:
            b = s.get("boarding") or 0
            a = s.get("alighting") or 0
            boarding_total += b
            alighting_total += a
        projected_onboard = boarding_total - alighting_total
        if projected_onboard is not None and projected_onboard != total_onboard:
            source_disagreement.append("occupancy_mismatch")
        if total_onboard == 0:
            unknowns.append("total_onboard_zero")
        # Revenue context
        revenue_total = sum(int(s.get("revenue_minor") or 0) for s in stopovers if s.get("revenue_minor") is not None)
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO occupancy_checkpoints(
                    checkpoint_id,trip_id,vehicle_id,conductor_id,total_onboard,checkpoint_name,
                    timestamp,latitude,longitude,accuracy_meters,source,confidence,
                    evidence_json,source_disagreement_json,unknowns_json,currency,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    checkpoint_id,
                    trip_id,
                    vehicle_id,
                    actor,
                    total_onboard,
                    checkpoint_name,
                    now,
                    lat,
                    lon,
                    acc,
                    source,
                    confidence,
                    json.dumps(evidence_ids or []),
                    json.dumps(source_disagreement),
                    json.dumps(unknowns),
                    trip.get("currency", "USD"),
                    now,
                ),
            )
        self.append_event(
            "occupancy.checkpoint",
            payload={
                "checkpoint_id": checkpoint_id,
                "trip_id": trip_id,
                "total_onboard": total_onboard,
                "projected_onboard": projected_onboard,
                "latitude": lat,
                "longitude": lon,
                "accuracy_meters": acc,
                "source": source,
                "confidence": confidence,
                "unknowns": unknowns,
                "source_disagreement": source_disagreement,
                "revenue_minor_total": revenue_total,
            },
            occurred_at=now,
            source=source,
            vehicle_id=vehicle_id,
            trip_id=trip_id,
            actor_type="user",
            actor_id=actor,
        )
        return self.get_occupancy_checkpoint(checkpoint_id)

    def get_occupancy_checkpoint(self, checkpoint_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM occupancy_checkpoints WHERE checkpoint_id=?", (checkpoint_id,)).fetchone()
        if not row:
            raise KeyError("checkpoint not found")
        return {
            "checkpoint_id": row["checkpoint_id"],
            "trip_id": row["trip_id"],
            "vehicle_id": row["vehicle_id"],
            "conductor_id": row["conductor_id"],
            "total_onboard": row["total_onboard"],
            "checkpoint_name": row["checkpoint_name"],
            "timestamp": row["timestamp"],
            "latitude": row["latitude"],
            "longitude": row["longitude"],
            "accuracy_meters": row["accuracy_meters"],
            "source": row["source"],
            "confidence": row["confidence"],
            "evidence_ids": json.loads(row["evidence_json"] or "[]"),
            "source_disagreement": json.loads(row["source_disagreement_json"] or "[]"),
            "unknowns": json.loads(row["unknowns_json"] or "[]"),
            "currency": row["currency"],
            "created_at": row["created_at"],
        }

    def list_occupancy_checkpoints(self, trip_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM occupancy_checkpoints WHERE trip_id=? ORDER BY timestamp",
                (trip_id,),
            ).fetchall()
        return [self.get_occupancy_checkpoint(row["checkpoint_id"]) for row in rows]

    # ---------- Auto checkpoint scheduling (3-4 random checkpoints per trip) ----------

    def schedule_checkpoints_for_trip(
        self,
        *,
        trip_id: str,
        checkpoint_count: int = 4,
    ) -> dict[str, Any]:
        trip = self.get_trip(trip_id)
        from datetime import timedelta as _td
        started = parse_timestamp(trip["started_at"])
        ended = parse_timestamp(trip.get("ended_at") or utc_now())
        duration = max(0, int((ended - started).total_seconds()))
        if duration < 600:
            checkpoint_count = 1
        elif duration < 1800:
            checkpoint_count = 2
        elif duration < 3600:
            checkpoint_count = 3
        else:
            checkpoint_count = min(4, checkpoint_count)

        import random
        schedules: list[dict[str, Any]] = []
        now = utc_now()
        with self._lock, self.connect() as conn:
            for i in range(checkpoint_count):
                offset = random.randint(60, max(60, duration - 60)) if duration > 120 else 60
                scheduled_at = (started + _td(seconds=offset)).isoformat()
                schedule_id = new_id("chkpt_sched")
                conn.execute(
                    """
                    INSERT INTO checkpoint_schedules(
                        schedule_id,trip_id,vehicle_id,checkpoint_sequence,scheduled_at,
                        status,created_at
                    ) VALUES(?,?,?,?,?,?,?)
                    """,
                    (schedule_id, trip_id, trip["vehicle_id"], i + 1, scheduled_at, "pending", now),
                )
                schedules.append(
                    {
                        "schedule_id": schedule_id,
                        "trip_id": trip_id,
                        "checkpoint_sequence": i + 1,
                        "scheduled_at": scheduled_at,
                        "status": "pending",
                    }
                )
        return {
            "trip_id": trip_id,
            "checkpoint_count": len(schedules),
            "schedules": schedules,
        }

    def get_pending_checkpoints(self, trip_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM checkpoint_schedules
                WHERE trip_id=? AND status='pending'
                ORDER BY checkpoint_sequence
                """,
                (trip_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def input_checkpoint_total_onboard(
        self,
        *,
        schedule_id: str,
        total_onboard: int,
        conductor_id: str,
    ) -> dict[str, Any]:
        require_non_negative(total_onboard, "total_onboard")
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM checkpoint_schedules WHERE schedule_id=?", (schedule_id,)
            ).fetchone()
        if not row:
            raise KeyError("checkpoint schedule not found")
        if row["status"] != "pending":
            return {
                "schedule_id": schedule_id,
                "status": row["status"],
                "message": "checkpoint already completed or cancelled",
            }
        trip_id = row["trip_id"]
        trip = self.get_trip(trip_id)
        now = utc_now()
        # Get current GPS location if available
        with self.connect() as conn:
            gps = conn.execute(
                "SELECT * FROM vehicle_current_location WHERE vehicle_id=? ORDER BY updated_at DESC LIMIT 1",
                (row["vehicle_id"] if "vehicle_id" in row.keys() else "",),
            ).fetchone()
        lat = gps["latitude"] if gps else None
        lon = gps["longitude"] if gps else None
        acc = gps["accuracy_meters"] if gps else None
        source = "gps" if gps else "conductor"
        confidence = 0.7 if acc is not None and acc <= 30 else 0.4
        unknowns: list[str] = []
        if not gps:
            unknowns.extend(["latitude", "longitude", "accuracy_meters"])
        # Create the actual checkpoint
        checkpoint_id = new_id("checkpoint")
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                UPDATE checkpoint_schedules
                SET status='completed',completed_at=?,total_onboard=?
                WHERE schedule_id=?
                """,
                (now, total_onboard, schedule_id),
            )
            conn.execute(
                """
                INSERT INTO occupancy_checkpoints(
                    checkpoint_id,trip_id,vehicle_id,conductor_id,total_onboard,checkpoint_name,
                    timestamp,latitude,longitude,accuracy_meters,source,confidence,
                    evidence_json,source_disagreement_json,unknowns_json,currency,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    checkpoint_id,
                    trip_id,
                    row["vehicle_id"],
                    conductor_id,
                    total_onboard,
                    "conductor_triggered_midpoint",
                    now,
                    lat,
                    lon,
                    acc,
                    source,
                    confidence,
                    json.dumps([]),
                    json.dumps([]),
                    json.dumps(unknowns),
                    trip.get("currency", "USD"),
                    now,
                ),
            )
        self.append_event(
            "occupancy.checkpoint",
            payload={
                "checkpoint_id": checkpoint_id,
                "schedule_id": schedule_id,
                "trip_id": trip_id,
                "total_onboard": total_onboard,
                "latitude": lat,
                "longitude": lon,
                "source": source,
                "confidence": confidence,
                "unknowns": unknowns,
            },
            occurred_at=now,
            source=source,
            vehicle_id=row["vehicle_id"],
            trip_id=trip_id,
            actor_type="user",
            actor_id=conductor_id,
        )
        return {
            "schedule_id": schedule_id,
            "checkpoint_id": checkpoint_id,
            "trip_id": trip_id,
            "total_onboard": total_onboard,
            "status": "completed",
            "timestamp": now,
            "unknowns": unknowns,
        }

    # ---------- Issue anonymous onboarding ticket (walk-on passenger) ----------

    def issue_onboarding_ticket(
        self,
        *,
        trip_id: str,
        conductor_id: str,
        ticket_id: str | None = None,
        boarding_location_name: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        accuracy_meters: float | None = None,
        expires_in_minutes: int | None = None,
    ) -> dict[str, Any]:
        trip = self.get_trip(trip_id)
        ticket_id = ticket_id or new_id("ticket")
        version = 1
        random_value = secrets.token_urlsafe(12)
        payload = f"{ticket_id}.{version}.{random_value}"
        signature = hmac.new(self._secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        now = utc_now()
        expires_at = None
        if expires_in_minutes is not None:
            from datetime import timedelta as _td
            expires_at = (datetime.now(timezone.utc) + _td(minutes=expires_in_minutes)).isoformat()
        lat = latitude
        lon = longitude
        acc = accuracy_meters
        source = "conductor"
        unknowns: list[str] = []
        with self.connect() as conn:
            gps = conn.execute(
                "SELECT * FROM vehicle_current_location WHERE vehicle_id=? ORDER BY updated_at DESC LIMIT 1",
                (trip["vehicle_id"],),
            ).fetchone()
            if gps:
                if lat is None:
                    lat = gps["latitude"]
                    unknowns.append("latitude")
                    source = "gps"
                if lon is None:
                    lon = gps["longitude"]
                    unknowns.append("longitude")
                    source = "gps"
                if acc is None:
                    acc = gps["accuracy_meters"] if gps["accuracy_meters"] is not None else None
                    unknowns.append("accuracy_meters")
            else:
                unknowns.extend(["latitude", "longitude", "accuracy_meters"])
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO onboarding_tickets(
                    ticket_id,trip_id,vehicle_id,conductor_id,version,random,signature,
                    boarding_location_name,boarding_latitude,boarding_longitude,
                    boarding_accuracy_meters,boarding_timestamp,expires_at,status,evidence_json,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    ticket_id,
                    trip_id,
                    trip["vehicle_id"],
                    conductor_id,
                    version,
                    random_value,
                    signature,
                    boarding_location_name,
                    lat,
                    lon,
                    acc,
                    now,
                    expires_at,
                    "issued",
                    json.dumps([]),
                    now,
                ),
            )
        self.append_event(
            "ticket.onboarding_issued",
            payload={
                "ticket_id": ticket_id,
                "trip_id": trip_id,
                "version": version,
                "boarding_location_name": boarding_location_name,
                "boarding_timestamp": now,
                "expires_at": expires_at,
                "unknowns": unknowns,
            },
            occurred_at=now,
            source=source,
            vehicle_id=trip["vehicle_id"],
            trip_id=trip_id,
            actor_type="user",
            actor_id=conductor_id,
        )
        return {
            "ticket_id": ticket_id,
            "trip_id": trip_id,
            "version": version,
            "random": random_value,
            "signature": signature,
            "boarding_timestamp": now,
            "expires_at": expires_at,
            "status": "issued",
            "boarding_location_name": boarding_location_name,
            "boarding_latitude": lat,
            "boarding_longitude": lon,
            "boarding_accuracy_meters": acc,
            "unknowns": unknowns,
        }

    # ---------- Stopover type input (popup when bus stops 5+ min) ----------

    def input_stopover_type(
        self,
        *,
        stopover_id: str,
        stopover_type: str,
        note: str | None = None,
        conductor_id: str = "conductor-test",
    ) -> dict[str, Any]:
        if stopover_type not in STOPOVER_TYPES:
            raise ValueError("invalid stopover_type")
        current = self.get_stopover(stopover_id)
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                "UPDATE stopovers SET stopover_type=?,conditional_reason=?,updated_at=? WHERE stopover_id=?",
                (stopover_type, note, now, stopover_id),
            )
        self.append_event(
            "stopover.type_confirmed",
            payload={
                "stopover_id": stopover_id,
                "stopover_type": stopover_type,
                "note": note,
                "previous_type": current.get("stopover_type"),
            },
            occurred_at=now,
            source="conductor",
            vehicle_id=current["vehicle_id"],
            trip_id=current["trip_id"],
            stopover_id=stopover_id,
            actor_type="user",
            actor_id=conductor_id,
        )
        return self.get_stopover(stopover_id)

    # ---------- Auto stopover detection from GPS (5+ min stops) ----------

    def auto_detect_stopover_from_gps(
        self,
        *,
        trip_id: str,
        vehicle_id: str,
        start_time: str,
        end_time: str | None = None,
        duration_seconds: int | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        accuracy_meters: float | None = None,
        source: str = "gps_auto",
    ) -> dict[str, Any]:
        """Create a candidate stopover from GPS data when bus stops 5+ minutes.
        Stopover type remains unknown until conductor/driver confirms via popup."""
        trip = self.get_trip(trip_id)
        if duration_seconds is not None and duration_seconds < 300:
            raise ValueError("stopover must be at least 300 seconds (5 minutes)")
        stopover_id = new_id("stopover")
        now = utc_now()
        start_dt = parse_timestamp(start_time)
        if end_time is None and duration_seconds is not None:
            end_time = (start_dt + timedelta(seconds=duration_seconds)).isoformat()
        if duration_seconds is None and end_time:
            duration_seconds = max(0, int((parse_timestamp(end_time) - start_dt).total_seconds()))
        with self._lock, self.connect() as conn:
            sequence_row = conn.execute(
                "SELECT COALESCE(MAX(stopover_sequence),0)+1 AS next FROM stopovers WHERE trip_id=?",
                (trip_id,),
            ).fetchone()
            sequence = int(sequence_row["next"])
            conn.execute(
                """
                INSERT INTO stopovers(
                    stopover_id,trip_id,vehicle_id,stopover_sequence,start_time,end_time,duration_seconds,
                    latitude,longitude,accuracy_meters,location_name,location_name_source,stopover_type,
                    type_confidence,detection_status,boarding,alighting,occupancy_before,occupancy_after,
                    paying,free,rejected,revenue_minor,revenue_recorded,counts_recorded,payment_type,fare_type,
                    currency,conditional_reason,note,source,evidence_json,conductor_confirmed,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    stopover_id,
                    trip_id,
                    vehicle_id,
                    sequence,
                    start_dt.isoformat(),
                    end_time,
                    duration_seconds,
                    latitude,
                    longitude,
                    accuracy_meters,
                    None,
                    "unknown",
                    "unknown",
                    0.0,
                    "candidate",
                    None, None, None, None,
                    None, None, None,
                    None, 0, 0,
                    "unknown", "unknown",
                    trip.get("currency", "USD"),
                    None, None,
                    source,
                    json.dumps([]),
                    0,
                    now,
                    now,
                ),
            )
        self.append_event(
            "stopover.auto_detected",
            payload={
                "stopover_id": stopover_id,
                "trip_id": trip_id,
                "start_time": start_dt.isoformat(),
                "end_time": end_time,
                "duration_seconds": duration_seconds,
                "latitude": latitude,
                "longitude": longitude,
                "source": source,
                "detection_status": "candidate",
            },
            occurred_at=start_dt.isoformat(),
            source=source,
            vehicle_id=vehicle_id,
            trip_id=trip_id,
            stopover_id=stopover_id,
            actor_type="system",
            actor_id="system",
        )
        return {
            "stopover_id": stopover_id,
            "trip_id": trip_id,
            "start_time": start_dt.isoformat(),
            "end_time": end_time,
            "duration_seconds": duration_seconds,
            "stopover_type": "unknown",
            "detection_status": "candidate",
            "note": "Stopover detected from GPS (5+ min halt). Conductor/driver must confirm stopover type via popup.",
        }

    # ---------- conductor-collected cash (Phase 0) ----------
    def record_walk_on_payment(
        self,
        trip_id: str,
        *,
        conductor_id: str,
        paying: int = 1,
        revenue_minor: int | None = None,
        currency: str = "USD",
        payment_type: str = "cash",
        fare_source: str = "conductor_passenger_agreement",
        suggested_fare_minor: int | None = None,
        agreed_fare_minor: int | None = None,
        free: int | None = None,
        rejected: int | None = None,
        receipt_reference: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        accuracy_meters: float | None = None,
        evidence_ids: list[str] | None = None,
        actor: str = "conductor-test",
    ) -> dict[str, Any]:
        trip = self.get_trip(trip_id)
        require_non_negative(paying, "paying")
        if revenue_minor is not None:
            require_minor_unit(revenue_minor, "revenue_minor")
        if suggested_fare_minor is not None:
            require_minor_unit(suggested_fare_minor, "suggested_fare_minor")
        if agreed_fare_minor is not None:
            require_minor_unit(agreed_fare_minor, "agreed_fare_minor")
        if free is not None:
            require_non_negative(free, "free")
        if rejected is not None:
            require_non_negative(rejected, "rejected")
        collection_id = new_id("collection")
        now = utc_now()
        lat = latitude
        lon = longitude
        acc = accuracy_meters
        source = "conductor"
        unknowns: list[str] = []
        with self.connect() as conn:
            gps = conn.execute(
                "SELECT * FROM vehicle_current_location WHERE vehicle_id=? ORDER BY updated_at DESC LIMIT 1",
                (trip["vehicle_id"],),
            ).fetchone()
            if gps:
                if lat is None:
                    lat = gps["latitude"]
                    unknowns.append("latitude")
                    source = "gps"
                if lon is None:
                    lon = gps["longitude"]
                    unknowns.append("longitude")
                    source = "gps"
                if acc is None:
                    acc = gps["accuracy_meters"] if gps["accuracy_meters"] is not None else None
                    unknowns.append("accuracy_meters")
            else:
                unknowns.extend(["latitude", "longitude", "accuracy_meters"])
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO conductor_collected_cash(
                    collection_id,trip_id,conductor_id,stopover_id,amount_minor,currency,
                    payment_type,fare_source,suggested_fare_minor,agreed_fare_minor,
                    paying,free,rejected,receipt_qr_id,printable_receipt_issued,
                    collected_at,location_latitude,location_longitude,location_accuracy_meters,
                    evidence_json,source,payment_status,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    collection_id,
                    trip_id,
                    conductor_id,
                    None,
                    revenue_minor,
                    currency,
                    payment_type,
                    fare_source,
                    suggested_fare_minor,
                    agreed_fare_minor,
                    paying,
                    free,
                    rejected,
                    None,
                    0,
                    now,
                    lat,
                    lon,
                    acc,
                    json.dumps(evidence_ids or []),
                    source,
                    "conductor_collected_cash_pending_reconciliation",
                    now,
                ),
            )
        self.append_event(
            "conductor.cash_collected",
            payload={
                "collection_id": collection_id,
                "trip_id": trip_id,
                "amount_minor": revenue_minor,
                "paying": paying,
                "free": free,
                "rejected": rejected,
                "payment_status": "conductor_collected_cash_pending_reconciliation",
                "fare_source": fare_source,
                "suggested_fare_minor": suggested_fare_minor,
                "agreed_fare_minor": agreed_fare_minor,
                "latitude": lat,
                "longitude": lon,
                "accuracy_meters": acc,
                "unknowns": unknowns,
            },
            occurred_at=now,
            source=source,
            vehicle_id=trip["vehicle_id"],
            trip_id=trip_id,
            actor_type="user",
            actor_id=conductor_id,
        )
        return {
            "collection_id": collection_id,
            "trip_id": trip_id,
            "conductor_id": conductor_id,
            "amount_minor": revenue_minor,
            "currency": currency,
            "payment_type": payment_type,
            "fare_source": fare_source,
            "suggested_fare_minor": suggested_fare_minor,
            "agreed_fare_minor": agreed_fare_minor,
            "paying": paying,
            "free": free,
            "rejected": rejected,
            "receipt_qr_id": None,
            "printable_receipt_issued": False,
            "collected_at": now,
            "location_latitude": lat,
            "location_longitude": lon,
            "location_accuracy_meters": acc,
            "payment_status": "conductor_collected_cash_pending_reconciliation",
            "unknowns": unknowns,
            "created_at": now,
        }

    # ---------- printable receipt QR (Phase 0) ----------
    def generate_printable_receipt_qr(
        self,
        trip_id: str,
        *,
        conductor_id: str,
        ticket_id: str | None = None,
        revenue_minor: int | None = None,
        currency: str = "USD",
        payment_type: str = "cash",
        receipt_reference: str | None = None,
        expires_in_minutes: int | None = None,
        actor: str = "conductor-test",
    ) -> dict[str, Any]:
        trip = self.get_trip(trip_id)
        if revenue_minor is not None:
            require_minor_unit(revenue_minor, "revenue_minor")
        receipt_qr_id = new_id("receipt_qr")
        receipt_id = new_id("receipt")
        version = 1
        random_value = secrets.token_urlsafe(12)
        payload = f"{receipt_id}.{version}.{random_value}"
        signature = hmac.new(self._secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        now = utc_now()
        expires_at = None
        if expires_in_minutes is not None:
            from datetime import timedelta as _td
            expires_at = (datetime.now(timezone.utc) + _td(minutes=expires_in_minutes)).isoformat()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO printable_receipt_qrs(
                    receipt_qr_id,receipt_id,trip_id,vehicle_id,conductor_id,ticket_id,
                    payment_transaction_id,payment_event_id,revenue_minor,currency,
                    payment_type,receipt_reference,version,random,signature,
                    issued_at,expires_at,status,evidence_json,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    receipt_qr_id,
                    receipt_id,
                    trip_id,
                    trip["vehicle_id"],
                    conductor_id,
                    ticket_id,
                    None,
                    None,
                    revenue_minor,
                    currency,
                    payment_type,
                    receipt_reference,
                    version,
                    random_value,
                    signature,
                    now,
                    expires_at,
                    "issued",
                    json.dumps([]),
                    now,
                ),
            )
        self.append_event(
            "receipt.qr_issued",
            payload={
                "receipt_qr_id": receipt_qr_id,
                "receipt_id": receipt_id,
                "trip_id": trip_id,
                "version": version,
                "revenue_minor": revenue_minor,
                "currency": currency,
                "payment_type": payment_type,
                "status": "issued",
                "expires_at": expires_at,
            },
            occurred_at=now,
            source="server",
            vehicle_id=trip["vehicle_id"],
            trip_id=trip_id,
            actor_type="system",
            actor_id=actor,
        )
        return {
            "receipt_qr_id": receipt_qr_id,
            "receipt_id": receipt_id,
            "trip_id": trip_id,
            "version": version,
            "random": random_value,
            "signature": signature,
            "issued_at": now,
            "expires_at": expires_at,
            "status": "issued",
            "currency": currency,
            "revenue_minor": revenue_minor,
            "payment_type": payment_type,
        }

    def verify_printable_receipt_qr(
        self,
        *,
        receipt_qr_id: str | None = None,
        receipt_id: str | None = None,
        signature: str | None = None,
    ) -> dict[str, Any]:
        with self.connect() as conn:
            if receipt_qr_id:
                row = conn.execute("SELECT * FROM printable_receipt_qrs WHERE receipt_qr_id=?", (receipt_qr_id,)).fetchone()
            elif receipt_id:
                row = conn.execute("SELECT * FROM printable_receipt_qrs WHERE receipt_id=?", (receipt_id,)).fetchone()
            else:
                raise ValueError("receipt_qr_id or receipt_id required")
        if not row:
            return {"accepted": False, "result": "not_found"}
        if row["status"] == "revoked":
            return {"accepted": False, "result": "revoked"}
        if row["status"] == "used":
            return {"accepted": False, "result": "already_used"}
        payload = f"{row['receipt_id']}.{row['version']}.{row['random']}"
        expected = hmac.new(self._secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if signature and signature != expected:
            return {"accepted": False, "result": "invalid_signature"}
        if row["expires_at"]:
            from datetime import datetime as _dt
            exp = parse_timestamp(row["expires_at"])
            if parse_timestamp(utc_now()) > exp:
                return {"accepted": False, "result": "expired"}
        return {
            "accepted": True,
            "result": "accepted",
            "receipt_qr_id": row["receipt_qr_id"],
            "receipt_id": row["receipt_id"],
            "trip_id": row["trip_id"],
            "version": row["version"],
            "revenue_minor": row["revenue_minor"],
            "currency": row["currency"],
            "payment_type": row["payment_type"],
            "status": row["status"],
            "issued_at": row["issued_at"],
            "expires_at": row["expires_at"],
        }

    # ---------- Fixed vehicle device: geofence (admin-set depot boundary) ----------

    def set_vehicle_geofence(
        self,
        *,
        vehicle_id: str,
        depot_latitude: float,
        depot_longitude: float,
        depot_radius_meters: float,
        geofence_name: str = "depot",
        active: bool = True,
        admin_id: str,
    ) -> dict[str, Any]:
        self.get_vehicle(vehicle_id)
        if not (-90 <= depot_latitude <= 90 and -180 <= depot_longitude <= 180):
            raise ValueError("invalid depot latitude/longitude")
        if depot_radius_meters < 50:
            raise ValueError("depot_radius_meters must be >= 50")
        geofence_id = new_id("geofence")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO vehicle_geofences(
                    geofence_id,vehicle_id,depot_latitude,depot_longitude,
                    depot_radius_meters,geofence_name,active,set_by_admin,set_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    geofence_id,
                    vehicle_id,
                    depot_latitude,
                    depot_longitude,
                    depot_radius_meters,
                    geofence_name,
                    int(active),
                    admin_id,
                    now,
                    now,
                ),
            )
        self.append_event(
            "vehicle.geofence_set",
            payload={
                "geofence_id": geofence_id,
                "vehicle_id": vehicle_id,
                "depot_latitude": depot_latitude,
                "depot_longitude": depot_longitude,
                "depot_radius_meters": depot_radius_meters,
                "active": active,
            },
            occurred_at=now,
            source="admin",
            vehicle_id=vehicle_id,
            actor_type="user",
            actor_id=admin_id,
        )
        return {
            "geofence_id": geofence_id,
            "vehicle_id": vehicle_id,
            "depot_latitude": depot_latitude,
            "depot_longitude": depot_longitude,
            "depot_radius_meters": depot_radius_meters,
            "geofence_name": geofence_name,
            "active": active,
            "set_by_admin": admin_id,
            "set_at": now,
        }

    def get_vehicle_geofence(self, vehicle_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM vehicle_geofences WHERE vehicle_id=? AND active=1 ORDER BY set_at DESC LIMIT 1",
                (vehicle_id,),
            ).fetchone()
        if not row:
            return None
        return {
            "geofence_id": row["geofence_id"],
            "vehicle_id": row["vehicle_id"],
            "depot_latitude": row["depot_latitude"],
            "depot_longitude": row["depot_longitude"],
            "depot_radius_meters": row["depot_radius_meters"],
            "geofence_name": row["geofence_name"],
            "active": bool(row["active"]),
            "set_by_admin": row["set_by_admin"],
            "set_at": row["set_at"],
            "updated_at": row["updated_at"],
        }

    # ---------- Fixed vehicle device: telemetry (GPS + ignition) ----------

    def record_vehicle_telemetry(
        self,
        *,
        vehicle_id: str,
        latitude: float,
        longitude: float,
        accuracy_meters: float | None = None,
        speed_meters_per_second: float | None = None,
        heading_degrees: float | None = None,
        odometer: float | None = None,
        engine_on: bool = False,
        timestamp: str | None = None,
        event_id: str | None = None,
        trip_id: str | None = None,
        source: str = "fixed_device",
        device_id: str | None = None,
        raw: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError("invalid latitude/longitude")
        occurred_at = timestamp or utc_now()
        event_id = event_id or new_id("telemetry")
        inserted, _ = self.record_location(
            vehicle_id=vehicle_id,
            latitude=latitude,
            longitude=longitude,
            timestamp=occurred_at,
            event_id=event_id,
            trip_id=trip_id,
            accuracy_meters=accuracy_meters,
            speed_meters_per_second=speed_meters_per_second,
            heading_degrees=heading_degrees,
            odometer=odometer,
            source=source,
            device_id=device_id,
            raw=raw,
        )
        return {
            "event_id": event_id,
            "vehicle_id": vehicle_id,
            "trip_id": trip_id,
            "timestamp": occurred_at,
            "latitude": latitude,
            "longitude": longitude,
            "engine_on": engine_on,
            "inserted": inserted,
        }

    # ---------- Auto trip detection from geofence ----------

    def auto_detect_trip(
        self,
        *,
        vehicle_id: str,
        detection_type: str,
        trigger_reason: str,
        geofence_id: str | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        timestamp: str | None = None,
    ) -> dict[str, Any]:
        if detection_type not in {"trip_start", "trip_end"}:
            raise ValueError("invalid detection_type")
        self.get_vehicle(vehicle_id)
        detection_id = new_id("autodetect")
        occurred_at = timestamp or utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO trip_auto_detection(
                    detection_id,trip_id,vehicle_id,detection_type,trigger_reason,
                    geofence_id,latitude,longitude,timestamp,source,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    detection_id,
                    None,
                    vehicle_id,
                    detection_type,
                    trigger_reason,
                    geofence_id,
                    latitude,
                    longitude,
                    occurred_at,
                    "system_auto",
                    occurred_at,
                ),
            )
        self.append_event(
            f"trip.auto_{detection_type}",
            payload={
                "detection_id": detection_id,
                "vehicle_id": vehicle_id,
                "detection_type": detection_type,
                "trigger_reason": trigger_reason,
                "geofence_id": geofence_id,
                "latitude": latitude,
                "longitude": longitude,
                "timestamp": occurred_at,
            },
            occurred_at=occurred_at,
            source="system_auto",
            vehicle_id=vehicle_id,
            actor_type="system",
            actor_id="system",
        )
        return {
            "detection_id": detection_id,
            "vehicle_id": vehicle_id,
            "detection_type": detection_type,
            "trigger_reason": trigger_reason,
            "timestamp": occurred_at,
            "confirmed": False,
        }

    def confirm_auto_trip(
        self,
        *,
        detection_id: str,
        trip_id: str,
        confirmed_by: str,
    ) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM trip_auto_detection WHERE detection_id=?", (detection_id,)
            ).fetchone()
        if not row:
            raise KeyError("detection not found")
        if row["confirmed"]:
            return {"detection_id": detection_id, "already_confirmed": True}
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                "UPDATE trip_auto_detection SET confirmed=1, confirmed_by=?, confirmed_at=? WHERE detection_id=?",
                (confirmed_by, now, detection_id),
            )
        self.append_event(
            "trip.auto_detect_confirmed",
            payload={
                "detection_id": detection_id,
                "trip_id": trip_id,
                "confirmed_by": confirmed_by,
                "confirmed_at": now,
            },
            occurred_at=now,
            source="admin",
            vehicle_id=row["vehicle_id"],
            trip_id=trip_id,
            actor_type="user",
            actor_id=confirmed_by,
        )
        return {
            "detection_id": detection_id,
            "trip_id": trip_id,
            "confirmed": True,
            "confirmed_by": confirmed_by,
            "confirmed_at": now,
        }

    # ---------- APC / CCTV third-party sensor counts ----------

    def record_apc_count(
        self,
        *,
        trip_id: str,
        vehicle_id: str,
        stopover_id: str | None = None,
        stop_sequence: int | None = None,
        stop_latitude: float | None = None,
        stop_longitude: float | None = None,
        boarding_count: int = 0,
        alighting_count: int = 0,
        timestamp: str | None = None,
        source: str = "apc_sensor",
        sensor_id: str | None = None,
        camera_id: str | None = None,
        confidence: float | None = None,
        evidence_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        self.get_trip(trip_id)
        require_non_negative(boarding_count, "boarding_count")
        require_non_negative(alighting_count, "alighting_count")
        if confidence is not None and not (0 <= confidence <= 1):
            raise ValueError("confidence must be between 0 and 1")
        apc_count_id = new_id("apc")
        occurred_at = timestamp or utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO apc_counts(
                    apc_count_id,trip_id,vehicle_id,stopover_id,stop_sequence,
                    stop_latitude,stop_longitude,boarding_count,alighting_count,
                    timestamp,source,sensor_id,camera_id,confidence,evidence_json,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    apc_count_id,
                    trip_id,
                    vehicle_id,
                    stopover_id,
                    stop_sequence,
                    stop_latitude,
                    stop_longitude,
                    boarding_count,
                    alighting_count,
                    occurred_at,
                    source,
                    sensor_id,
                    camera_id,
                    confidence,
                    json.dumps(evidence_ids or []),
                    occurred_at,
                ),
            )
        self.append_event(
            "apc.count_recorded",
            payload={
                "apc_count_id": apc_count_id,
                "trip_id": trip_id,
                "stopover_id": stopover_id,
                "stop_sequence": stop_sequence,
                "boarding_count": boarding_count,
                "alighting_count": alighting_count,
                "source": source,
                "sensor_id": sensor_id,
                "camera_id": camera_id,
                "confidence": confidence,
            },
            occurred_at=occurred_at,
            source=source,
            vehicle_id=vehicle_id,
            trip_id=trip_id,
            stopover_id=stopover_id,
            actor_type="device",
            actor_id=sensor_id or source,
        )
        return {
            "apc_count_id": apc_count_id,
            "trip_id": trip_id,
            "boarding_count": boarding_count,
            "alighting_count": alighting_count,
            "timestamp": occurred_at,
            "source": source,
        }

    def list_apc_counts(self, trip_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM apc_counts WHERE trip_id=? ORDER BY timestamp",
                (trip_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    # ---------- Cash handover: conductor -> admin ----------

    def record_cash_handover(
        self,
        *,
        trip_id: str,
        conductor_id: str,
        amount_minor: int,
        currency: str = "USD",
        collected_by_conductor_minor: int,
        agreed_by_admin_minor: int | None = None,
        admin_id: str | None = None,
        handover_timestamp: str | None = None,
        receipt_reference: str | None = None,
        evidence_ids: list[str] | None = None,
        shortage_minor: int | None = None,
        overage_minor: int | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        trip = self.get_trip(trip_id)
        require_minor_unit(amount_minor, "amount_minor")
        require_minor_unit(collected_by_conductor_minor, "collected_by_conductor_minor")
        if agreed_by_admin_minor is not None:
            require_minor_unit(agreed_by_admin_minor, "agreed_by_admin_minor")
        if shortage_minor is not None:
            require_minor_unit(shortage_minor, "shortage_minor")
        if overage_minor is not None:
            require_minor_unit(overage_minor, "overage_minor")
        handover_id = new_id("handover")
        occurred_at = handover_timestamp or utc_now()
        status = "agreed" if agreed_by_admin_minor is not None else "pending_review"
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO cash_handover_records(
                    handover_id,trip_id,vehicle_id,conductor_id,admin_id,amount_minor,
                    currency,collected_by_conductor_minor,agreed_by_admin_minor,
                    handover_timestamp,receipt_reference,evidence_json,shortage_minor,
                    overage_minor,notes,status,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    handover_id,
                    trip_id,
                    trip["vehicle_id"],
                    conductor_id,
                    admin_id,
                    amount_minor,
                    currency,
                    collected_by_conductor_minor,
                    agreed_by_admin_minor,
                    occurred_at,
                    receipt_reference,
                    json.dumps(evidence_ids or []),
                    shortage_minor,
                    overage_minor,
                    notes,
                    status,
                    occurred_at,
                ),
            )
        self.append_event(
            "conductor.cash_handover",
            payload={
                "handover_id": handover_id,
                "trip_id": trip_id,
                "conductor_id": conductor_id,
                "admin_id": admin_id,
                "amount_minor": amount_minor,
                "collected_by_conductor_minor": collected_by_conductor_minor,
                "agreed_by_admin_minor": agreed_by_admin_minor,
                "status": status,
                "shortage_minor": shortage_minor,
                "overage_minor": overage_minor,
            },
            occurred_at=occurred_at,
            source="conductor",
            vehicle_id=trip["vehicle_id"],
            trip_id=trip_id,
            actor_type="user",
            actor_id=conductor_id,
        )
        return {
            "handover_id": handover_id,
            "trip_id": trip_id,
            "vehicle_id": trip["vehicle_id"],
            "conductor_id": conductor_id,
            "admin_id": admin_id,
            "amount_minor": amount_minor,
            "currency": currency,
            "collected_by_conductor_minor": collected_by_conductor_minor,
            "agreed_by_admin_minor": agreed_by_admin_minor,
            "status": status,
            "shortage_minor": shortage_minor,
            "overage_minor": overage_minor,
            "handover_timestamp": occurred_at,
        }

    def list_cash_handovers(self, trip_id: str | None = None, conductor_id: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM cash_handover_records WHERE 1=1"
        params: list[Any] = []
        if trip_id:
            query += " AND trip_id=?"
            params.append(trip_id)
        if conductor_id:
            query += " AND conductor_id=?"
            params.append(conductor_id)
        query += " ORDER BY handover_timestamp DESC"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    # ---------- Admin: close trip (admin/auditor only) ----------

    def close_trip(
        self,
        *,
        trip_id: str,
        admin_id: str,
        closing_reason: str,
        final_revenue_minor: int | None = None,
        final_occupancy_end: int | None = None,
        evidence_ids: list[str] | None = None,
        approval_notes: str | None = None,
    ) -> dict[str, Any]:
        trip = self.get_trip(trip_id)
        if trip["status"] == "completed":
            raise ValueError("trip already completed")
        if final_revenue_minor is not None:
            require_minor_unit(final_revenue_minor, "final_revenue_minor")
        if final_occupancy_end is not None:
            require_non_negative(final_occupancy_end, "final_occupancy_end")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                "UPDATE trips SET ended_at=?,status='completed',occupancy_end=?,updated_at=? WHERE trip_id=?",
                (now, final_occupancy_end, now, trip_id),
            )
            conn.execute("UPDATE vehicles SET status='available',updated_at=? WHERE vehicle_id=?", (now, trip["vehicle_id"]))
        self.append_event(
            "trip.admin_closed",
            payload={
                "trip_id": trip_id,
                "admin_id": admin_id,
                "closing_reason": closing_reason,
                "final_revenue_minor": final_revenue_minor,
                "final_occupancy_end": final_occupancy_end,
                "approval_notes": approval_notes,
            },
            occurred_at=now,
            source="admin",
            vehicle_id=trip["vehicle_id"],
            trip_id=trip_id,
            actor_type="user",
            actor_id=admin_id,
        )
        return {
            "trip_id": trip_id,
            "status": "completed",
            "closed_by": admin_id,
            "closed_at": now,
            "closing_reason": closing_reason,
            "final_revenue_minor": final_revenue_minor,
            "final_occupancy_end": final_occupancy_end,
        }

    # ---------- Admin: daily submission to accounting ----------

    def submit_daily(
        self,
        *,
        admin_id: str,
        submission_date: str,
        total_cash_minor: int,
        total_trips: int,
        total_variance_minor: int | None = None,
        evidence_ids: list[str] | None = None,
        accounting_period: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        require_minor_unit(total_cash_minor, "total_cash_minor")
        require_non_negative(total_trips, "total_trips")
        if total_variance_minor is not None:
            require_minor_unit(total_variance_minor, "total_variance_minor")
        submission_id = new_id("daily_submission")
        now = utc_now()
        period = accounting_period or submission_date[:7]
        self.append_event(
            "admin.daily_submission",
            payload={
                "submission_id": submission_id,
                "admin_id": admin_id,
                "submission_date": submission_date,
                "total_cash_minor": total_cash_minor,
                "total_trips": total_trips,
                "total_variance_minor": total_variance_minor,
                "accounting_period": period,
                "notes": notes,
            },
            occurred_at=now,
            source="admin",
            actor_type="user",
            actor_id=admin_id,
        )
        return {
            "submission_id": submission_id,
            "admin_id": admin_id,
            "submission_date": submission_date,
            "total_cash_minor": total_cash_minor,
            "total_trips": total_trips,
            "total_variance_minor": total_variance_minor,
            "accounting_period": period,
            "status": "submitted",
            "submitted_at": now,
        }

    # ---------- Offline event queue ----------

    def queue_offline_event(
        self,
        *,
        event_type: str,
        payload: dict[str, Any],
        occurred_at: str | None = None,
        source: str = "offline_queue",
        vehicle_id: str | None = None,
        trip_id: str | None = None,
        device_id: str | None = None,
    ) -> dict[str, Any]:
        queue_id = new_id("queue")
        received_at = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO offline_event_queue(
                    queue_id,event_type,payload_json,occurred_at,received_at,
                    source,vehicle_id,trip_id,device_id,retry_count,last_error,
                    synced,synced_at,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    queue_id,
                    event_type,
                    json.dumps(payload, sort_keys=True, default=str),
                    occurred_at,
                    received_at,
                    source,
                    vehicle_id,
                    trip_id,
                    device_id,
                    0,
                    None,
                    0,
                    None,
                    received_at,
                ),
            )
        self.append_event(
            "offline.event_queued",
            payload={
                "queue_id": queue_id,
                "event_type": event_type,
                "vehicle_id": vehicle_id,
                "trip_id": trip_id,
            },
            occurred_at=received_at,
            source=source,
            vehicle_id=vehicle_id,
            trip_id=trip_id,
            actor_type="device",
            actor_id=device_id or source,
        )
        return {
            "queue_id": queue_id,
            "event_type": event_type,
            "synced": False,
            "queued_at": received_at,
        }

    def get_unsynced_offline_events(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM offline_event_queue WHERE synced=0 ORDER BY created_at LIMIT ?",
                (min(max(limit, 1), 1000),),
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_offline_event_synced(self, queue_id: str, synced_at: str | None = None) -> bool:
        synced_at = synced_at or utc_now()
        with self._lock, self.connect() as conn:
            cursor = conn.execute(
                "UPDATE offline_event_queue SET synced=1, synced_at=? WHERE queue_id=? AND synced=0",
                (synced_at, queue_id),
            )
            return cursor.rowcount == 1

    def add_stopover(
        self,
        trip_id: str,
        *,
        start_time: str,
        end_time: str | None = None,
        duration_seconds: int | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        accuracy_meters: float | None = None,
        location_name: str | None = None,
        stopover_type: str = "unknown",
        boarding: int | None = None,
        alighting: int | None = None,
        occupancy_before: int | None = None,
        occupancy_after: int | None = None,
        paying: int | None = None,
        free: int | None = None,
        rejected: int | None = None,
        revenue_minor: int | None = None,
        payment_type: str = "unknown",
        fare_type: str = "unknown",
        currency: str = CURRENCY,
        conditional_reason: str | None = None,
        note: str | None = None,
        evidence_ids: list[str] | None = None,
        source: str = "conductor",
        conductor_confirmed: bool = True,
        stopover_id: str | None = None,
        actor: str = "conductor-test",
    ) -> dict[str, Any]:
        trip = self.get_trip(trip_id)
        if stopover_type not in STOPOVER_TYPES:
            raise ValueError("invalid stopover_type")
        for name, value in {
            "boarding": boarding,
            "alighting": alighting,
            "occupancy_before": occupancy_before,
            "occupancy_after": occupancy_after,
            "paying": paying,
            "free": free,
            "rejected": rejected,
        }.items():
            if value is not None:
                require_non_negative(value, name)
        if revenue_minor is not None:
            require_minor_unit(revenue_minor, "revenue_minor")
        if latitude is not None and not (-90 <= latitude <= 90):
            raise ValueError("invalid latitude")
        if longitude is not None and not (-180 <= longitude <= 180):
            raise ValueError("invalid longitude")

        start_dt = parse_timestamp(start_time)
        if duration_seconds is None:
            if end_time:
                duration_seconds = max(0, int((parse_timestamp(end_time) - start_dt).total_seconds()))
            else:
                duration_seconds = None
        if duration_seconds is not None:
            require_non_negative(duration_seconds, "duration_seconds")
        if end_time is None and duration_seconds is not None:
            end_time = (start_dt + timedelta(seconds=duration_seconds)).isoformat()
        counts_recorded = any(v is not None for v in [boarding, alighting, occupancy_before, occupancy_after, paying, free, rejected])
        revenue_recorded = revenue_minor is not None
        stopover_id = stopover_id or new_id("stopover")
        now = utc_now()
        with self._lock, self.connect() as conn:
            sequence_row = conn.execute("SELECT COALESCE(MAX(stopover_sequence),0)+1 AS next FROM stopovers WHERE trip_id=?", (trip_id,)).fetchone()
            sequence = int(sequence_row["next"])
            conn.execute(
                """
                INSERT INTO stopovers(
                    stopover_id,trip_id,vehicle_id,stopover_sequence,start_time,end_time,duration_seconds,
                    latitude,longitude,accuracy_meters,location_name,location_name_source,stopover_type,
                    type_confidence,detection_status,boarding,alighting,occupancy_before,occupancy_after,
                    paying,free,rejected,revenue_minor,revenue_recorded,counts_recorded,payment_type,fare_type,
                    currency,conditional_reason,note,source,evidence_json,conductor_confirmed,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    stopover_id,
                    trip_id,
                    trip["vehicle_id"],
                    sequence,
                    start_dt.isoformat(),
                    end_time,
                    duration_seconds,
                    latitude,
                    longitude,
                    accuracy_meters,
                    location_name,
                    "conductor" if location_name else "unknown",
                    stopover_type,
                    1.0 if stopover_type != "unknown" else 0.0,
                    "conductor_confirmed" if conductor_confirmed else "candidate",
                    boarding,
                    alighting,
                    occupancy_before,
                    occupancy_after,
                    paying,
                    free,
                    rejected,
                    revenue_minor,
                    int(revenue_recorded),
                    int(counts_recorded),
                    payment_type,
                    fare_type,
                    currency,
                    conditional_reason,
                    note,
                    source,
                    json.dumps(evidence_ids or []),
                    int(conductor_confirmed),
                    now,
                    now,
                ),
            )
        self.append_event(
            "conductor.stopover_reported" if source == "conductor" else "stopover.confirmed",
            payload={"stopover": self.get_stopover(stopover_id)},
            occurred_at=start_dt.isoformat(),
            source=source,
            vehicle_id=trip["vehicle_id"],
            trip_id=trip_id,
            stopover_id=stopover_id,
            actor_type="user" if source == "conductor" else "system",
            actor_id=actor,
        )
        return self.get_stopover(stopover_id)

    def get_stopover(self, stopover_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM stopovers WHERE stopover_id=?", (stopover_id,)).fetchone()
        if not row:
            raise KeyError("stopover not found")
        return _stopover_dict(row)

    def list_stopovers(self, trip_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM stopovers WHERE trip_id=? ORDER BY start_time,stopover_sequence", (trip_id,)).fetchall()
        return [_stopover_dict(row) for row in rows]

    def list_pending_stopover_types(self, trip_id: str) -> list[dict[str, Any]]:
        """Return stopovers that need conductor type confirmation (GPS-detected candidates)."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM stopovers
                WHERE trip_id=? AND stopover_type='unknown' AND detection_status='candidate'
                ORDER BY start_time
                """,
                (trip_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def correct_stopover(
        self,
        stopover_id: str,
        *,
        field_name: str,
        corrected_value: Any,
        reason: str,
        evidence_ids: list[str] | None = None,
        actor: str = "conductor-test",
        approved_by: str | None = None,
    ) -> dict[str, Any]:
        current = self.get_stopover(stopover_id)
        allowed = {
            "start_time",
            "end_time",
            "duration_seconds",
            "latitude",
            "longitude",
            "location_name",
            "stopover_type",
            "boarding",
            "alighting",
            "occupancy_before",
            "occupancy_after",
            "paying",
            "free",
            "rejected",
            "revenue_minor",
            "payment_type",
            "fare_type",
            "note",
            "conditional_reason",
        }
        if field_name not in allowed:
            raise ValueError("field_name not correctable")
        if field_name == "stopover_type" and corrected_value not in STOPOVER_TYPES:
            raise ValueError("invalid stopover_type")
        if field_name in {"boarding", "alighting", "occupancy_before", "occupancy_after", "paying", "free", "rejected", "duration_seconds"}:
            require_non_negative(corrected_value, field_name)
        if field_name == "revenue_minor":
            require_minor_unit(corrected_value, field_name)
        original_value = current.get(field_name)
        correction_id = new_id("correction")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO stopover_corrections(
                    correction_id,stopover_id,field_name,original_value_json,corrected_value_json,
                    reason,evidence_json,actor_id,approved_by,created_at,correction_of
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    correction_id,
                    stopover_id,
                    field_name,
                    json.dumps(original_value, default=str),
                    json.dumps(corrected_value, default=str),
                    reason,
                    json.dumps(evidence_ids or []),
                    actor,
                    approved_by,
                    now,
                    original_value if isinstance(original_value, str) else None,
                ),
            )
            conn.execute(f"UPDATE stopovers SET {field_name}=?,correction_count=correction_count+1,updated_at=? WHERE stopover_id=?", (corrected_value, now, stopover_id))
            if field_name == "revenue_minor":
                conn.execute("UPDATE stopovers SET revenue_recorded=1 WHERE stopover_id=?", (stopover_id,))
            if field_name in {"boarding", "alighting", "occupancy_before", "occupancy_after", "paying", "free", "rejected"}:
                conn.execute("UPDATE stopovers SET counts_recorded=1 WHERE stopover_id=?", (stopover_id,))
        self.append_event(
            "stopover.corrected",
            payload={"correction_id": correction_id, "field_name": field_name, "original_value": original_value, "corrected_value": corrected_value, "reason": reason, "evidence_ids": evidence_ids or []},
            source="conductor" if not approved_by else "auditor",
            vehicle_id=current["vehicle_id"],
            trip_id=current["trip_id"],
            stopover_id=stopover_id,
            actor_type="user",
            actor_id=actor,
            causation_id=correction_id,
        )
        return self.get_stopover(stopover_id)

    def informal_stops(self, *, radius_meters: float = 50.0) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM stopovers WHERE latitude IS NOT NULL AND longitude IS NOT NULL").fetchall()
        return cluster_informal_stops([_stopover_dict(row) for row in rows], radius_meters=radius_meters)

    def trip_reconciliation(self, trip_id: str) -> dict[str, Any]:
        trip = self.get_trip(trip_id)
        vehicle = self.get_vehicle(trip["vehicle_id"])
        stopovers = self.list_stopovers(trip_id)
        aggregate = aggregate_trip(stopovers, capacity=vehicle["capacity"])
        with self.connect() as conn:
            corrections = conn.execute(
                """
                SELECT sc.* FROM stopover_corrections sc
                JOIN stopovers s ON s.stopover_id=sc.stopover_id
                WHERE s.trip_id=? ORDER BY sc.created_at
                """,
                (trip_id,),
            ).fetchall()
            remittances = conn.execute("SELECT * FROM conductor_remittances WHERE trip_id=?", (trip_id,)).fetchall()
        conductor_revenue = aggregate["totals"]["revenue_minor_total"]
        remitted = sum(int(r["amount_minor"]) for r in remittances if r["payment_type"] == "cash") if remittances else None
        revenue_variance = None
        if conductor_revenue is not None and remitted is not None:
            revenue_variance = conductor_revenue - remitted
            aggregate["mismatch_flags"].append("remittance_variance" if revenue_variance else "remittance_match")
        return {
            "trip_id": trip_id,
            "vehicle_id": trip["vehicle_id"],
            "conductor_id": trip["conductor_id"],
            "capacity": vehicle["capacity"],
            **aggregate,
            "corrections": [dict(c) for c in corrections],
            "correction_count": len(corrections),
            "conductor_reported_revenue_minor": conductor_revenue,
            "remitted_cash_minor": remitted,
            "revenue_variance_minor": revenue_variance,
            "revenue_status": "unknown" if conductor_revenue is None else "conductor_reported_not_independently_verified",
            "human_review_required": bool(aggregate["issues"] or aggregate["source_disagreement"] or aggregate["unknowns"] or revenue_variance),
        }

    # ---------- unified trip report (Phase 0) ----------
    def unified_trip_report(self, trip_id: str) -> dict[str, Any]:
        trip = self.get_trip(trip_id)
        vehicle = self.get_vehicle(trip["vehicle_id"])
        stopovers = self.list_stopovers(trip_id)
        checkpoints = self.list_occupancy_checkpoints(trip_id)
        reconciliation = self.trip_reconciliation(trip_id)
        efficiency = self.trip_efficiency(trip_id)
        cost = self.trip_cost(trip_id)
        with self.connect() as conn:
            collections = conn.execute(
                "SELECT * FROM conductor_collected_cash WHERE trip_id=? ORDER BY collected_at",
                (trip_id,),
            ).fetchall()
            receipts = conn.execute(
                "SELECT * FROM printable_receipt_qrs WHERE trip_id=? ORDER BY issued_at",
                (trip_id,),
            ).fetchall()
            events = conn.execute(
                "SELECT * FROM events WHERE trip_id=? ORDER BY occurred_at",
                (trip_id,),
            ).fetchall()
        collected_cash_total = sum(int(c["amount_minor"]) for c in collections if c["amount_minor"] is not None)
        paying_total = sum(int(c["paying"] or 0) for c in collections)
        free_total = sum(int(c["free"] or 0) for c in collections)
        rejected_total = sum(int(c["rejected"] or 0) for c in collections)
        checkpoint_total = sum(int(c["total_onboard"]) for c in checkpoints)
        last_checkpoint = checkpoints[-1] if checkpoints else None
        revenue_total = reconciliation.get("totals", {}).get("revenue_minor_total")
        remitted = reconciliation.get("remitted_cash_minor")
        revenue_variance = reconciliation.get("revenue_variance_minor")
        cash_variance = None
        if collected_cash_total is not None and remitted is not None:
            cash_variance = collected_cash_total - remitted
        issues = list(reconciliation.get("issues", []))
        unknowns = list(reconciliation.get("unknowns", []))
        source_disagreement = list(reconciliation.get("source_disagreement", []))
        mismatch_flags = list(reconciliation.get("mismatch_flags", []))
        if cash_variance is not None and cash_variance != 0:
            mismatch_flags.append("cash_collected_vs_remitted_variance")
        if last_checkpoint and last_checkpoint.get("source_disagreement"):
            source_disagreement.extend(last_checkpoint["source_disagreement"])
        if last_checkpoint and last_checkpoint.get("unknowns"):
            unknowns.extend(last_checkpoint["unknowns"])
        human_review_required = bool(
            issues or source_disagreement or unknowns or mismatch_flags
            or revenue_variance or cash_variance or reconciliation.get("human_review_required")
        )
        return {
            "trip_id": trip_id,
            "vehicle_id": trip["vehicle_id"],
            "bus_number": vehicle["bus_number"],
            "conductor_id": trip["conductor_id"],
            "route_name": trip["route_name"],
            "province": trip["province"],
            "trip_started_at": trip["started_at"],
            "trip_ended_at": trip.get("ended_at"),
            "trip_status": trip["status"],
            "capacity": vehicle["capacity"],
            "currency": trip.get("currency", "USD"),
            "mode": "ScheduledPlusWalkOn",
            "checkpoints": checkpoints,
            "last_checkpoint": last_checkpoint,
            "checkpoint_count": len(checkpoints),
            "last_checkpoint_total_onboard": last_checkpoint["total_onboard"] if last_checkpoint else None,
            "checkpoint_projected_onboard": last_checkpoint.get("payload", {}).get("projected_onboard") if last_checkpoint else None,
            "stopovers": stopovers,
            "stopover_count": len(stopovers),
            "boarding_total": reconciliation.get("totals", {}).get("boarding_total"),
            "alighting_total": reconciliation.get("totals", {}).get("alighting_total"),
            "paying_total": paying_total,
            "free_total": free_total,
            "rejected_total": rejected_total,
            "conductor_collected_cash_total_minor": collected_cash_total,
            "revenue_minor_total": revenue_total,
            "revenue_status": reconciliation.get("revenue_status"),
            "remitted_cash_minor": remitted,
            "revenue_variance_minor": revenue_variance,
            "cash_collected_vs_remitted_variance_minor": cash_variance,
            "receipts": [
                {
                    "receipt_qr_id": r["receipt_qr_id"],
                    "receipt_id": r["receipt_id"],
                    "version": r["version"],
                    "revenue_minor": r["revenue_minor"],
                    "currency": r["currency"],
                    "payment_type": r["payment_type"],
                    "status": r["status"],
                    "issued_at": r["issued_at"],
                    "expires_at": r["expires_at"],
                }
                for r in receipts
            ],
            "receipt_count": len(receipts),
            "collections": [
                {
                    "collection_id": c["collection_id"],
                    "amount_minor": c["amount_minor"],
                    "currency": c["currency"],
                    "payment_type": c["payment_type"],
                    "fare_source": c["fare_source"],
                    "suggested_fare_minor": c["suggested_fare_minor"],
                    "agreed_fare_minor": c["agreed_fare_minor"],
                    "paying": c["paying"],
                    "free": c["free"],
                    "rejected": c["rejected"],
                    "payment_status": c["payment_status"],
                    "collected_at": c["collected_at"],
                }
                for c in collections
            ],
            "collection_count": len(collections),
            "reconciliation": reconciliation,
            "efficiency": efficiency,
            "trip_cost": cost,
            "issues": sorted(set(issues)),
            "mismatch_flags": sorted(set(mismatch_flags)),
            "source_disagreement": sorted(set(source_disagreement)),
            "unknowns": sorted(set(unknowns)),
            "human_review_required": human_review_required,
            "value_type": "conductor_reported_measured_inferred_unknown",
            "evidence_bound": True,
            "ai_cannot_verify_or_approve": True,
            "generated_at": utc_now(),
        }

    def remittance(
        self,
        *,
        conductor_id: str,
        amount_minor: int,
        trip_id: str | None = None,
        shift_id: str | None = None,
        payment_type: str = "cash",
        remitted_at: str | None = None,
        remitted_to: str | None = None,
        receipt_reference: str | None = None,
        verified: bool = False,
        verified_by: str | None = None,
        actor: str = "conductor-test",
        currency: str = CURRENCY,
    ) -> dict[str, Any]:
        require_minor_unit(amount_minor, "amount_minor")
        remittance_id = new_id("remittance")
        remitted_at = remitted_at or utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO conductor_remittances(
                    remittance_id,trip_id,conductor_id,shift_id,amount_minor,currency,payment_type,
                    remitted_at,remitted_to,receipt_reference,verified,verified_by,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (remittance_id, trip_id, conductor_id, shift_id, amount_minor, currency, payment_type, remitted_at, remitted_to, receipt_reference, int(verified), verified_by, utc_now()),
            )
        self.audit("conductor.remittance_recorded", actor=actor, payload={"remittance_id": remittance_id, "amount_minor": amount_minor, "verified": verified, "payment_type": payment_type}, trip_id=trip_id)
        return {"remittance_id": remittance_id, "trip_id": trip_id, "conductor_id": conductor_id, "amount_minor": amount_minor, "currency": currency, "payment_type": payment_type, "remitted_at": remitted_at, "verified": verified}

    def record_fuel(
        self,
        *,
        vehicle_id: str,
        quantity: float | None = None,
        total_minor: int | None = None,
        price_per_unit_minor: int | None = None,
        timestamp: str | None = None,
        trip_id: str | None = None,
        odometer: float | None = None,
        vendor: str | None = None,
        receipt_reference: str | None = None,
        source_document: str | None = None,
        payment_status: str = "unpaid",
        verified: bool = False,
        verified_by: str | None = None,
        actor: str = "mechanic-test",
        correction_of: str | None = None,
        currency: str = CURRENCY,
    ) -> dict[str, Any]:
        self.get_vehicle(vehicle_id)
        if quantity is not None and quantity < 0:
            raise ValueError("quantity cannot be negative")
        if total_minor is not None:
            require_minor_unit(total_minor, "total_minor")
        if price_per_unit_minor is not None:
            require_minor_unit(price_per_unit_minor, "price_per_unit_minor")
        fuel_record_id = new_id("fuel")
        timestamp = timestamp or utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO fuel_records(
                    fuel_record_id,vehicle_id,trip_id,timestamp,quantity,price_per_unit_minor,total_minor,
                    currency,odometer,vendor,receipt_reference,source_document,payment_status,verified,
                    verified_by,correction_of,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (fuel_record_id, vehicle_id, trip_id, timestamp, quantity, price_per_unit_minor, total_minor, currency, odometer, vendor, receipt_reference, source_document, payment_status, int(verified), verified_by, correction_of, utc_now()),
            )
        self.audit("fuel.purchased", actor=actor, payload={"fuel_record_id": fuel_record_id, "quantity": quantity, "total_minor": total_minor, "verified": verified}, vehicle_id=vehicle_id, trip_id=trip_id)
        return {"fuel_record_id": fuel_record_id, "vehicle_id": vehicle_id, "trip_id": trip_id, "quantity": quantity, "total_minor": total_minor, "currency": currency, "verified": verified, "receipt_reference": receipt_reference, "source_document": source_document}

    # ---------- efficiency + cost ----------
    def trip_efficiency(self, trip_id: str) -> dict[str, Any]:
        trip = self.get_trip(trip_id)
        stopovers = self.list_stopovers(trip_id)
        reconciliation = self.trip_reconciliation(trip_id)
        locations = self.trip_location_history(trip_id, limit=5000)
        idle_seconds = sum(int(s.get("duration_seconds") or 0) for s in stopovers)
        ended_at = trip.get("ended_at")
        duration_seconds = None
        if ended_at:
            # Keep sub-minute precision so a 0.3 s seed record reads as 0.3 s, not 0 s.
            duration_seconds = max(
                0.0,
                (parse_timestamp(ended_at) - parse_timestamp(trip["started_at"])).total_seconds(),
            )
            if duration_seconds >= 60:
                duration_seconds = int(round(duration_seconds))
        distance_km = None
        distance_source = "unknown"
        # GPS is the authoritative distance source. A manually supplied odometer pair is
        # kept only as a cross-check: nothing in the sandbox captures a verified reading.
        from .domain import gps_trace_summary

        gps = gps_trace_summary(locations)
        distance_km = gps["distance_km"]
        if distance_km is not None:
            distance_source = "gps"
        odometer_cross_check_km = None
        if trip.get("odometer_start") is not None and trip.get("odometer_end") is not None:
            odometer_cross_check_km = max(0.0, float(trip["odometer_end"]) - float(trip["odometer_start"]))
        gps_coverage_ratio = None
        if duration_seconds and gps["span_seconds"] is not None and duration_seconds > 0:
            gps_coverage_ratio = min(1.0, gps["span_seconds"] / duration_seconds)
        return {
            "trip_id": trip_id,
            "vehicle_id": trip["vehicle_id"],
            "conductor_id": trip["conductor_id"],
            "route": trip.get("route_name"),
            "distance_km": distance_km,
            "distance_source": distance_source,
            "distance_method": gps["method"] if distance_km is not None else None,
            "odometer_cross_check_km": odometer_cross_check_km,
            "gps_point_count": gps["point_count"],
            "gps_skipped_point_count": gps["skipped_point_count"],
            "gps_low_accuracy_point_count": gps["low_accuracy_point_count"],
            "gps_first_fix_at": gps["first_fix_at"],
            "gps_last_fix_at": gps["last_fix_at"],
            "gps_largest_gap_seconds": gps["largest_gap_seconds"],
            "gps_coverage_ratio": gps_coverage_ratio,
            "duration_seconds": duration_seconds,
            "duration_hours": duration_seconds / 3600 if duration_seconds is not None else None,
            "idle_stopover_seconds_included": idle_seconds,
            "idle_minutes": idle_seconds / 60,
            "moving_minutes": max(0.0, (duration_seconds - idle_seconds) / 60) if duration_seconds is not None else None,
            "stopover_count": len(stopovers),
            "stopover_minutes": idle_seconds / 60,
            "stopover_count_confirmed": sum(1 for s in stopovers if s.get("conductor_confirmed")),
            "boarding_total": reconciliation["totals"].get("boarding_total"),
            "alighting_total": reconciliation["totals"].get("alighting_total"),
            "occupancy_start": trip.get("occupancy_start"),
            "occupancy_end": trip.get("occupancy_end"),
            "capacity": self.get_vehicle(trip["vehicle_id"])["capacity"],
            "revenue_minor": reconciliation.get("conductor_reported_revenue_minor"),
            "paying_count": reconciliation["totals"].get("paying_total"),
            "free_count": reconciliation["totals"].get("free_total"),
            "conditional": True,
            "unknowns": reconciliation.get("unknowns", []),
            "mismatch_flags": reconciliation.get("mismatch_flags", []),
            "value_type": "measured_reported_inferred_conditional_unknown_separated",
        }

    def trip_report(self, trip_id: str, *, currency: str = "PHP") -> dict[str, Any]:
        """Human-readable trip report: labelled display values + plain-language findings.

        Presentation shaping lives in `app.reporting`; this method only gathers records.
        """
        from .reporting import build_trip_report

        trip = self.get_trip(trip_id)
        efficiency = self.trip_efficiency(trip_id)
        reconciliation = self.trip_reconciliation(trip_id)
        try:
            vehicle = self.get_vehicle(trip["vehicle_id"])
        except (KeyError, ValueError):
            vehicle = None
        return build_trip_report(
            trip, efficiency, reconciliation, currency=currency, vehicle=vehicle
        )

    def trip_cost(self, trip_id: str, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
        efficiency = self.trip_efficiency(trip_id)
        trip = self.get_trip(trip_id)
        reconciliation = self.trip_reconciliation(trip_id)
        with self.connect() as conn:
            verified_maintenance = conn.execute(
                "SELECT COALESCE(SUM(total_cost_minor),0) AS total FROM service_events WHERE vehicle_id=? AND performed_at>=? AND verified=1",
                (trip["vehicle_id"], trip["started_at"]),
            ).fetchone()
            verified_fuel = conn.execute(
                "SELECT COALESCE(SUM(total_minor),0) AS total FROM fuel_records WHERE vehicle_id=? AND timestamp>=? AND verified=1",
                (trip["vehicle_id"], trip["started_at"]),
            ).fetchone()
        data: dict[str, Any] = {
            "trip_id": trip_id,
            "currency": CURRENCY,
            "distance_km": efficiency.get("distance_km"),
            "duration_hours": efficiency.get("duration_hours"),
            "revenue_minor": efficiency.get("revenue_minor"),
            "revenue_status": reconciliation.get("revenue_status"),
            "paying_count": efficiency.get("paying_count"),
            "boarded_count": efficiency.get("boarding_total"),
            "idle_minutes": efficiency.get("idle_minutes"),
            "stopover_minutes": efficiency.get("stopover_minutes"),
            "actual_fuel_cost_minor": verified_fuel["total"] or None,
            "actual_maintenance_cost_minor": verified_maintenance["total"] or None,
            "mismatch_flags": efficiency.get("mismatch_flags", []),
            "evidence_ids": [e["event_id"] for e in self.events(trip_id=trip_id, limit=100)],
        }
        data.update(overrides or {})
        result = calculate_trip_cost(data)
        result["unknowns"] = sorted(set(result["unknowns"] + reconciliation.get("unknowns", []) + efficiency.get("unknowns", [])))
        result.update({"trip_id": trip_id, "efficiency": efficiency, "reconciliation": reconciliation})
        return result

    def fleet_efficiency(self, *, period_days: int = 30) -> dict[str, Any]:
        trips = self.list_trips(status="completed")
        per_trip = [self.trip_efficiency(t["trip_id"]) for t in trips]
        verified_fuel = self._scalar("SELECT COALESCE(SUM(total_minor),0) FROM fuel_records WHERE verified=1")
        verified_maintenance = self._scalar("SELECT COALESCE(SUM(total_cost_minor),0) FROM service_events WHERE verified=1")
        verified_invoices = self._scalar("SELECT COALESCE(SUM(total_minor),0) FROM invoices WHERE verified=1")
        return {
            "period_days": period_days,
            "trip_count": len(per_trip),
            "trips": per_trip,
            "totals": {
                "distance_km": _sum_floats(t.get("distance_km") for t in per_trip),
                "idle_minutes": _sum_floats(t.get("idle_minutes") for t in per_trip),
                "stopover_count": sum(int(t.get("stopover_count") or 0) for t in per_trip),
                "boarding_total": _sum_ints(t.get("boarding_total") for t in per_trip),
                "alighting_total": _sum_ints(t.get("alighting_total") for t in per_trip),
                "revenue_minor": _sum_ints(t.get("revenue_minor") for t in per_trip),
            },
            "verified_fuel_expense_minor": verified_fuel,
            "verified_maintenance_expense_minor": verified_maintenance,
            "verified_invoice_total_minor": verified_invoices,
            "conditional": True,
            "unknowns": ["unverified_source_records", "allocation", "fuel", "tire", "brake", "mechanical", "condition", "savings_baseline"],
            "mismatch_flags": sorted({m for t in per_trip for m in t.get("mismatch_flags", [])}),
        }

    # ---------- maintenance + service roster ----------
    def register_component(
        self,
        *,
        vehicle_id: str,
        component_type: str,
        component_id: str | None = None,
        name: str | None = None,
        position: str | None = None,
        serial_number: str | None = None,
        manufacturer: str | None = None,
        model: str | None = None,
        installed_at: str | None = None,
        installation_odometer: float | None = None,
        next_due_at: str | None = None,
        next_due_odometer: float | None = None,
        next_due_engine_hours: float | None = None,
        service_interval_km: float | None = None,
        service_interval_hours: float | None = None,
        service_interval_days: int | None = None,
        expected_life_km: float | None = None,
        expected_life_days: int | None = None,
        replacement_cost_minor: int | None = None,
        condition_status: str = "unknown",
        inspection_required: bool = False,
        safety_critical: bool = False,
        priority: str = "routine",
        policy_source: str = "operator",
        policy_version: str | None = None,
        warranty: str | None = None,
        evidence_ids: list[str] | None = None,
        actor: str = "mechanic-test",
    ) -> dict[str, Any]:
        self.get_vehicle(vehicle_id)
        if component_type not in COMPONENT_TYPES:
            raise ValueError("invalid component_type")
        if replacement_cost_minor is not None:
            require_minor_unit(replacement_cost_minor, "replacement_cost_minor")
        component_id = component_id or new_id("component")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO maintenance_components(
                    component_id,vehicle_id,component_type,name,position,serial_number,manufacturer,model,
                    installed_at,installation_odometer,next_due_at,next_due_odometer,next_due_engine_hours,
                    service_interval_km,service_interval_hours,service_interval_days,expected_life_km,
                    expected_life_days,replacement_cost_minor,condition_status,inspection_required,
                    safety_critical,priority,policy_source,policy_version,warranty,evidence_json,created_at,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    component_id,
                    vehicle_id,
                    component_type,
                    name or component_type,
                    position,
                    serial_number,
                    manufacturer,
                    model,
                    installed_at,
                    installation_odometer,
                    next_due_at,
                    next_due_odometer,
                    next_due_engine_hours,
                    service_interval_km,
                    service_interval_hours,
                    service_interval_days,
                    expected_life_km,
                    expected_life_days,
                    replacement_cost_minor,
                    condition_status,
                    int(inspection_required),
                    int(safety_critical),
                    priority,
                    policy_source,
                    policy_version,
                    warranty,
                    json.dumps(evidence_ids or []),
                    now,
                    now,
                ),
            )
        self.audit("maintenance.component_registered", actor=actor, payload={"component_id": component_id, "component_type": component_type}, vehicle_id=vehicle_id)
        return self.get_component(component_id)

    def get_component(self, component_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM maintenance_components WHERE component_id=?", (component_id,)).fetchone()
        if not row:
            raise KeyError("component not found")
        return _json_fields(dict(row), ["evidence_json"])

    def list_components(self, *, vehicle_id: str | None = None, component_type: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM maintenance_components WHERE 1=1"
        params: list[Any] = []
        if vehicle_id:
            query += " AND vehicle_id=?"
            params.append(vehicle_id)
        if component_type:
            query += " AND component_type=?"
            params.append(component_type)
        query += " ORDER BY vehicle_id,component_type,name"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [_json_fields(dict(row), ["evidence_json"]) for row in rows]

    def record_service(
        self,
        *,
        vehicle_id: str,
        component_id: str | None = None,
        service_type: str = "inspect",
        service_name: str | None = None,
        performed_at: str | None = None,
        odometer: float | None = None,
        engine_hours: float | None = None,
        mechanic_id: str | None = None,
        vendor: str | None = None,
        work_order_id: str | None = None,
        condition_before: str | None = None,
        condition_after: str | None = None,
        measured_value: float | None = None,
        parts: list[dict[str, Any]] | None = None,
        parts_cost_minor: int | None = None,
        labor_cost_minor: int | None = None,
        total_cost_minor: int | None = None,
        currency: str = CURRENCY,
        evidence_ids: list[str] | None = None,
        verified: bool = False,
        verified_by: str | None = None,
        correction_of: str | None = None,
        correction_reason: str | None = None,
        next_due_at: str | None = None,
        next_due_odometer: float | None = None,
        next_due_engine_hours: float | None = None,
        condition_status: str | None = None,
        inspection_required: bool | None = None,
        actor: str = "mechanic-test",
    ) -> dict[str, Any]:
        self.get_vehicle(vehicle_id)
        for name, value in {"parts_cost_minor": parts_cost_minor, "labor_cost_minor": labor_cost_minor, "total_cost_minor": total_cost_minor}.items():
            if value is not None:
                require_minor_unit(value, name)
        service_event_id = new_id("service")
        performed_at = performed_at or utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO service_events(
                    service_event_id,vehicle_id,component_id,service_type,service_name,performed_at,odometer,
                    engine_hours,mechanic_id,vendor,work_order_id,condition_before,condition_after,measured_value,
                    parts_json,parts_cost_minor,labor_cost_minor,total_cost_minor,currency,evidence_json,
                    verified,verified_by,correction_of,correction_reason,created_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (service_event_id, vehicle_id, component_id, service_type, service_name or service_type, performed_at, odometer, engine_hours, mechanic_id, vendor, work_order_id, condition_before, condition_after, measured_value, json.dumps(parts or []), parts_cost_minor, labor_cost_minor, total_cost_minor, currency, json.dumps(evidence_ids or []), int(verified), verified_by, correction_of, correction_reason, utc_now()),
            )
            if component_id:
                updates = ["last_service_at=?", "last_service_odometer=?", "last_service_engine_hours=?", "updated_at=?"]
                params: list[Any] = [performed_at, odometer, engine_hours, utc_now()]
                if next_due_at is not None:
                    updates.append("next_due_at=?")
                    params.append(next_due_at)
                if next_due_odometer is not None:
                    updates.append("next_due_odometer=?")
                    params.append(next_due_odometer)
                if next_due_engine_hours is not None:
                    updates.append("next_due_engine_hours=?")
                    params.append(next_due_engine_hours)
                if condition_status is not None:
                    updates.append("condition_status=?")
                    params.append(condition_status)
                if inspection_required is not None:
                    updates.append("inspection_required=?")
                    params.append(int(inspection_required))
                params.append(component_id)
                conn.execute(f"UPDATE maintenance_components SET {', '.join(updates)} WHERE component_id=?", params)
        event_type = "maintenance.service_performed"
        if service_type == "replace":
            event_type = "maintenance.part_replaced"
        elif service_type == "rotate":
            event_type = "tire.rotated" if self._component_type(component_id) == "tire" else "maintenance.service_performed"
        elif service_type == "inspect":
            event_type = "maintenance.inspection_completed"
        self.audit(event_type, actor=actor, payload={"service_event_id": service_event_id, "component_id": component_id, "service_type": service_type, "verified": verified, "total_cost_minor": total_cost_minor}, vehicle_id=vehicle_id)
        return {"service_event_id": service_event_id, "vehicle_id": vehicle_id, "component_id": component_id, "service_type": service_type, "performed_at": performed_at, "total_cost_minor": total_cost_minor, "verified": verified, "correction_of": correction_of}

    def _component_type(self, component_id: str | None) -> str | None:
        if not component_id:
            return None
        with self.connect() as conn:
            row = conn.execute("SELECT component_type FROM maintenance_components WHERE component_id=?", (component_id,)).fetchone()
        return row["component_type"] if row else None

    def service_roster(self, *, vehicle_id: str | None = None, current_date: str | None = None) -> list[dict[str, Any]]:
        current_date = current_date or utc_now()
        components = self.list_components(vehicle_id=vehicle_id)
        output = []
        for component in components:
            with self.connect() as conn:
                vehicle_odometer = conn.execute(
                    "SELECT MAX(odometer) AS odometer FROM location_events WHERE vehicle_id=? AND odometer IS NOT NULL",
                    (component["vehicle_id"],),
                ).fetchone()
                reading_odometer = conn.execute(
                    "SELECT MAX(odometer) AS odometer FROM odometer_readings WHERE vehicle_id=?",
                    (component["vehicle_id"],),
                ).fetchone()
            candidates = [
                component.get("current_odometer"),
                vehicle_odometer["odometer"] if vehicle_odometer else None,
                reading_odometer["odometer"] if reading_odometer else None,
                component.get("last_service_odometer"),
                component.get("installation_odometer"),
            ]
            known_odometer = [float(value) for value in candidates if value is not None]
            current_odometer = max(known_odometer) if known_odometer else None
            current_engine_hours = component.get("current_engine_hours")
            if current_engine_hours is None:
                with self.connect() as conn:
                    hours_reading = conn.execute("SELECT MAX(engine_hours) AS hours FROM odometer_readings WHERE vehicle_id=? AND engine_hours IS NOT NULL", (component["vehicle_id"],)).fetchone()
                current_engine_hours = hours_reading["hours"] if hours_reading else None
            result = service_due(component, current_odometer=current_odometer, current_engine_hours=current_engine_hours, current_date=current_date)
            output.append(result)
        return output

    def component_history(self, component_id: str) -> list[dict[str, Any]]:
        component = self.get_component(component_id)
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM service_events WHERE component_id=? ORDER BY performed_at", (component_id,)).fetchall()
        history = [dict(row) for row in rows]
        return [{"component": component, "events": history}]

    def create_work_order(
        self,
        *,
        vehicle_id: str,
        title: str,
        component_id: str | None = None,
        service_type: str = "inspect",
        description: str | None = None,
        priority: str = "routine",
        safety_critical: bool = False,
        created_by: str = "mechanic-test",
        assigned_to: str | None = None,
        vendor: str | None = None,
        estimated_cost_minor: int | None = None,
        evidence_ids: list[str] | None = None,
        work_order_id: str | None = None,
        actor: str = "mechanic-test",
    ) -> dict[str, Any]:
        self.get_vehicle(vehicle_id)
        if estimated_cost_minor is not None:
            require_minor_unit(estimated_cost_minor, "estimated_cost_minor")
        work_order_id = work_order_id or new_id("work-order")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO work_orders(
                    work_order_id,vehicle_id,component_id,title,service_type,description,priority,safety_critical,
                    status,created_by,assigned_to,vendor,created_at,estimated_cost_minor,currency,evidence_json,updated_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (work_order_id, vehicle_id, component_id, title, service_type, description, priority, int(safety_critical), "proposed", created_by, assigned_to, vendor, now, estimated_cost_minor, CURRENCY, json.dumps(evidence_ids or []), now),
            )
        self.audit("maintenance.work_order_created", actor=actor, payload={"work_order_id": work_order_id, "safety_critical": safety_critical}, vehicle_id=vehicle_id)
        return self.get_work_order(work_order_id)

    def get_work_order(self, work_order_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM work_orders WHERE work_order_id=?", (work_order_id,)).fetchone()
        if not row:
            raise KeyError("work order not found")
        return _json_fields(dict(row), ["evidence_json"])

    def list_work_orders(
        self,
        *,
        vehicle_id: str | None = None,
        status: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM work_orders WHERE 1=1"
        params: list[Any] = []
        if vehicle_id:
            query += " AND vehicle_id=?"
            params.append(vehicle_id)
        if status:
            query += " AND status=?"
            params.append(status)
        query += " ORDER BY created_at DESC"
        if limit is not None:
            query += " LIMIT ? OFFSET ?"
            params.extend([max(0, int(limit)), max(0, int(offset))])
        elif offset:
            query += " LIMIT -1 OFFSET ?"
            params.append(max(0, int(offset)))
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [_json_fields(dict(row), ["evidence_json"]) for row in rows]

    def transition_work_order(
        self,
        work_order_id: str,
        *,
        action: str,
        actor: str,
        approved_by: str | None = None,
        actual_cost_minor: int | None = None,
        invoice_id: str | None = None,
        notes: str | None = None,
    ) -> dict[str, Any]:
        current = self.get_work_order(work_order_id)
        transitions = {
            "approve": {"proposed", "deferred"},
            "schedule": {"approved", "proposed"},
            "start": {"approved", "scheduled"},
            "complete": {"in_progress", "approved", "scheduled"},
            "cancel": {"proposed", "approved", "scheduled", "in_progress", "deferred"},
            "defer": {"proposed", "approved", "scheduled", "overdue"},
        }
        if action not in transitions:
            raise ValueError("invalid action")
        if current["status"] not in transitions[action]:
            raise ValueError(f"cannot {action} from {current['status']}")
        if action == "approve" and current["created_by"] == actor and not approved_by:
            raise ValueError("separation_of_duties_required")
        if action == "complete":
            if current["safety_critical"] and not approved_by:
                raise ValueError("safety_critical_completion_requires_review")
            if actual_cost_minor is not None:
                require_minor_unit(actual_cost_minor, "actual_cost_minor")

        new_status = {"approve": "approved", "schedule": "scheduled", "start": "in_progress", "complete": "completed", "cancel": "cancelled", "defer": "deferred"}[action]
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                UPDATE work_orders SET status=?,approved_by=COALESCE(?,approved_by),
                    approved_at=CASE WHEN ?='approve' THEN ? ELSE approved_at END,
                    completed_at=CASE WHEN ?='complete' THEN ? ELSE completed_at END,
                    actual_cost_minor=COALESCE(?,actual_cost_minor),invoice_id=COALESCE(?,invoice_id),
                    notes=COALESCE(?,notes),updated_at=? WHERE work_order_id=?
                """,
                (new_status, approved_by or actor if action == "approve" else approved_by, action, now, action, now, actual_cost_minor, invoice_id, notes, now, work_order_id),
            )
        event_type = "maintenance.work_order_" + {"approve": "approved", "schedule": "approved", "start": "started", "complete": "completed", "cancel": "cancelled", "defer": "deferred"}.get(action, action)
        self.audit(event_type, actor=actor, payload={"work_order_id": work_order_id, "approved_by": approved_by, "actual_cost_minor": actual_cost_minor}, vehicle_id=current["vehicle_id"])
        return self.get_work_order(work_order_id)

    # ---------- invoices + accounting + financial controls ----------
    def record_invoice(
        self,
        *,
        vendor: str,
        invoice_number: str,
        invoice_date: str,
        amount_minor: int,
        total_minor: int,
        tax_minor: int = 0,
        discount_minor: int = 0,
        currency: str = CURRENCY,
        vehicle_id: str | None = None,
        component_id: str | None = None,
        work_order_id: str | None = None,
        receipt_reference: str | None = None,
        source_document: str | None = None,
        payment_status: str = "unpaid",
        created_by: str = "mechanic-test",
        invoice_id: str | None = None,
    ) -> dict[str, Any]:
        require_minor_unit(amount_minor, "amount_minor")
        require_minor_unit(tax_minor, "tax_minor")
        require_minor_unit(discount_minor, "discount_minor")
        require_minor_unit(total_minor, "total_minor")
        invoice_id = invoice_id or new_id("invoice")
        with self.connect() as conn:
            existing = [dict(row) for row in conn.execute("SELECT * FROM invoices").fetchall()]
        checks = invoice_checks(
            {
                "invoice_id": invoice_id,
                "vendor": vendor,
                "invoice_number": invoice_number,
                "invoice_date": invoice_date,
                "amount_minor": amount_minor,
                "tax_minor": tax_minor,
                "discount_minor": discount_minor,
                "total_minor": total_minor,
                "receipt_reference": receipt_reference,
                "source_document": source_document,
                "payment_status": payment_status,
            },
            existing_invoices=existing,
        )
        if checks["issues"]:
            raise ValueError(",".join(checks["issues"]))

        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO invoices(
                    invoice_id,vendor,invoice_number,invoice_date,vehicle_id,component_id,work_order_id,
                    amount_minor,tax_minor,discount_minor,total_minor,currency,receipt_reference,source_document,
                    payment_status,created_by,created_at,reconciliation_status
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'unreconciled')
                """,
                (invoice_id, vendor, invoice_number, invoice_date, vehicle_id, component_id, work_order_id, amount_minor, tax_minor, discount_minor, total_minor, currency, receipt_reference, source_document, payment_status, created_by, utc_now()),
            )
        self.audit("maintenance.invoice_recorded", actor=created_by, payload={"invoice_id": invoice_id, "total_minor": total_minor, "unknowns": checks["unknowns"]}, vehicle_id=vehicle_id)
        return {"invoice_id": invoice_id, "vendor": vendor, "invoice_number": invoice_number, "total_minor": total_minor, "currency": currency, "checks": checks, "verified": False, "reconciliation_status": "unreconciled"}

    def list_invoices(
        self,
        *,
        vehicle_id: str | None = None,
        verified: bool | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM invoices WHERE 1=1"
        params: list[Any] = []
        if vehicle_id:
            query += " AND vehicle_id=?"
            params.append(vehicle_id)
        if verified is not None:
            query += " AND verified=?"
            params.append(int(verified))
        query += " ORDER BY invoice_date DESC"
        if limit is not None:
            query += " LIMIT ? OFFSET ?"
            params.extend([max(0, int(limit)), max(0, int(offset))])
        elif offset:
            query += " LIMIT -1 OFFSET ?"
            params.append(max(0, int(offset)))
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def verify_invoice(self, invoice_id: str, *, verified_by: str, approved_by: str | None = None, payment_status: str | None = None, reconciliation_status: str | None = None) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM invoices WHERE invoice_id=?", (invoice_id,)).fetchone()
            if not row:
                raise KeyError("invoice not found")
            existing = [dict(r) for r in conn.execute("SELECT * FROM invoices").fetchall() if r["invoice_id"] != invoice_id]
            checks = invoice_checks(dict(row), existing_invoices=existing)
            if checks["issues"]:
                raise ValueError(",".join(checks["issues"]))
            conn.execute(
                """
                UPDATE invoices SET verified=1,verified_by=?,approved_by=COALESCE(?,approved_by),
                    payment_status=COALESCE(?,payment_status),reconciliation_status=COALESCE(?,reconciliation_status)
                WHERE invoice_id=?
                """,
                (verified_by, approved_by or verified_by, payment_status, reconciliation_status or "reconciliation_pending", invoice_id),
            )
        self.audit("maintenance.invoice_verified", actor=verified_by, payload={"invoice_id": invoice_id, "approved_by": approved_by, "checks": checks}, vehicle_id=row["vehicle_id"] if row else None)
        return {"invoice_id": invoice_id, "verified": True, "checks": checks}

    def post_journal(
        self,
        *,
        source_type: str,
        source_id: str,
        event_type: str,
        lines: list[dict[str, Any]],
        created_by: str,
        memo: str | None = None,
        occurred_at: str | None = None,
        accounting_period: str | None = None,
        correlation_id: str | None = None,
        reversal_of: str | None = None,
        source_event_id: str | None = None,
        currency: str = CURRENCY,
    ) -> dict[str, Any]:
        checks = check_ledger_balance(lines, currency=currency)
        if not checks["balanced"]:
            raise ValueError("unbalanced_or_invalid_journal:" + ",".join(checks["issues"]))
        period = accounting_period or (occurred_at or utc_now())[:7]
        with self._lock, self.connect() as conn:
            period_row = conn.execute("SELECT status FROM accounting_periods WHERE period=?", (period,)).fetchone()
            if period_row and period_row["status"] != "open":
                raise ValueError("accounting_period_not_open")
            conn.execute("INSERT OR IGNORE INTO accounting_periods(period,status) VALUES(?,'open')", (period,))
            journal_id = new_id("journal")
            conn.execute("BEGIN")
            conn.execute(
                """
                INSERT INTO journals(
                    journal_id,source_type,source_id,event_type,occurred_at,posted_at,currency,memo,
                    created_by,correlation_id,reversal_of,status,accounting_period,source_event_id
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (journal_id, source_type, source_id, event_type, occurred_at or utc_now(), utc_now(), currency, memo, created_by, correlation_id, reversal_of, "posted", period, source_event_id),
            )
            for line in lines:
                conn.execute(
                    """
                    INSERT INTO journal_lines(
                        journal_line_id,journal_id,account,debit_minor,credit_minor,description,
                        vehicle_id,trip_id,component_id,conductor_id,cost_center
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        new_id("line"),
                        journal_id,
                        line["account"],
                        line.get("debit_minor", 0),
                        line.get("credit_minor", 0),
                        line.get("description"),
                        line.get("vehicle_id"),
                        line.get("trip_id"),
                        line.get("component_id"),
                        line.get("conductor_id"),
                        line.get("cost_center"),
                    ),
                )
            conn.execute("COMMIT")
        self.audit("accounting.journal_posted", actor=created_by, payload={"journal_id": journal_id, "source_type": source_type, "source_id": source_id, "event_type": event_type}, correlation_id=correlation_id, causation_id=source_event_id)
        return self.get_journal(journal_id)

    def get_journal(self, journal_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            journal = conn.execute("SELECT * FROM journals WHERE journal_id=?", (journal_id,)).fetchone()
            if not journal:
                raise KeyError("journal not found")
            lines = conn.execute("SELECT * FROM journal_lines WHERE journal_id=?", (journal_id,)).fetchall()
        result = dict(journal)
        result["lines"] = [dict(line) for line in lines]
        result["checks"] = check_ledger_balance(
            [{"account": line["account"], "debit_minor": line["debit_minor"], "credit_minor": line["credit_minor"]} for line in lines]
        )
        return result

    def list_journals(self, *, source_type: str | None = None, source_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        query = "SELECT journal_id FROM journals WHERE 1=1"
        params: list[Any] = []
        if source_type:
            query += " AND source_type=?"
            params.append(source_type)
        if source_id:
            query += " AND source_id=?"
            params.append(source_id)
        query += " ORDER BY posted_at DESC LIMIT ?"
        params.append(min(max(limit, 1), 1000))
        with self.connect() as conn:
            ids = [row["journal_id"] for row in conn.execute(query, params).fetchall()]
        return [self.get_journal(journal_id) for journal_id in ids]

    def reverse_journal(self, journal_id: str, *, reversal_reason: str, created_by: str) -> dict[str, Any]:
        original = self.get_journal(journal_id)
        reversal_lines = reverse_journal_lines(original["lines"])
        reversal = self.post_journal(
            source_type="reversal",
            source_id=journal_id,
            event_type="accounting.journal_reversed",
            lines=[
                {"account": line["account"], "debit_minor": line["debit_minor"], "credit_minor": line["credit_minor"], "description": "Reversal: " + (line.get("description") or ""), "vehicle_id": line.get("vehicle_id"), "trip_id": line.get("trip_id"), "component_id": line.get("component_id"), "conductor_id": line.get("conductor_id"), "cost_center": line.get("cost_center")}
                for line in reversal_lines
            ],
            created_by=created_by,
            memo="Reversal of " + journal_id + ": " + reversal_reason,
            reversal_of=journal_id,
            correlation_id=original.get("correlation_id"),
            source_event_id=journal_id,
            currency=original["currency"],
        )
        return reversal

    def trial_balance(self) -> dict[str, Any]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT account, SUM(debit_minor) AS debit_minor, SUM(credit_minor) AS credit_minor
                FROM journal_lines GROUP BY account ORDER BY account
                """
            ).fetchall()
        accounts = [{"account": r["account"], "debit_minor": r["debit_minor"], "credit_minor": r["credit_minor"], "balance_minor": r["debit_minor"] - r["credit_minor"]} for r in rows]
        total_debit = sum(a["debit_minor"] for a in accounts)
        total_credit = sum(a["credit_minor"] for a in accounts)
        return {"accounts": accounts, "total_debit_minor": total_debit, "total_credit_minor": total_credit, "balanced": total_debit == total_credit, "currency": CURRENCY}

    def post_conductor_revenue(self, *, trip_id: str, conductor_id: str, amount_minor: int, source_id: str, created_by: str) -> dict[str, Any]:
        require_minor_unit(amount_minor, "amount_minor")
        return self.post_journal(
            source_type="conductor_collection",
            source_id=source_id,
            event_type="conductor.collection_reported",
            lines=[
                {"account": "conductor_cash_clearing", "debit_minor": amount_minor, "trip_id": trip_id, "conductor_id": conductor_id},
                {"account": "passenger_revenue", "credit_minor": amount_minor, "trip_id": trip_id, "conductor_id": conductor_id},
            ],
            created_by=created_by,
            memo="Conductor revenue; policy + verification separate",
            correlation_id=trip_id,
        )

    def post_conductor_remittance(self, *, conductor_id: str, amount_minor: int, source_id: str, created_by: str, trip_id: str | None = None) -> dict[str, Any]:
        require_minor_unit(amount_minor, "amount_minor")
        return self.post_journal(
            source_type="conductor_remittance",
            source_id=source_id,
            event_type="conductor.remittance_recorded",
            lines=[
                {"account": "bank", "debit_minor": amount_minor, "trip_id": trip_id, "conductor_id": conductor_id},
                {"account": "conductor_cash_clearing", "credit_minor": amount_minor, "trip_id": trip_id, "conductor_id": conductor_id},
            ],
            created_by=created_by,
            correlation_id=trip_id,
        )

    def post_verified_maintenance_invoice(self, invoice_id: str, *, created_by: str, account: str = "maintenance_expense") -> dict[str, Any]:
        if account not in {"maintenance_expense", "tire_expense", "brake_expense", "fuel_expense"}:
            raise ValueError("invalid expense account")
        with self.connect() as conn:
            invoice = conn.execute("SELECT * FROM invoices WHERE invoice_id=?", (invoice_id,)).fetchone()
        if not invoice:
            raise KeyError("invoice not found")
        if not invoice["verified"] or not invoice["approved_by"]:
            raise ValueError("verified_and_approved_invoice_required")
        existing = self.list_journals(source_type="maintenance_invoice", source_id=invoice_id, limit=10)
        if any(j["event_type"] == "maintenance.invoice_verified" for j in existing):
            raise ValueError("duplicate_posting")
        total = int(invoice["total_minor"])
        return self.post_journal(
            source_type="maintenance_invoice",
            source_id=invoice_id,
            event_type="maintenance.invoice_verified",
            lines=[
                {"account": account, "debit_minor": total, "vehicle_id": invoice["vehicle_id"], "component_id": invoice["component_id"]},
                {"account": "accounts_payable", "credit_minor": total, "vehicle_id": invoice["vehicle_id"], "component_id": invoice["component_id"]},
            ],
            created_by=created_by,
            memo="Verified invoice; tax/capital/accrual policy requires accounting review",
            correlation_id=invoice["work_order_id"],
            source_event_id=invoice_id,
            currency=invoice["currency"],
        )

    def reconciliation(self) -> dict[str, Any]:
        trial = self.trial_balance()
        invoice_issues: list[dict[str, Any]] = []
        with self.connect() as conn:
            verified_unposted = [dict(r) for r in conn.execute("SELECT * FROM invoices WHERE verified=1 AND reconciliation_status!='reconciled'").fetchall()]
            verified_fuel_unrecorded = [dict(r) for r in conn.execute("SELECT * FROM fuel_records WHERE verified=1").fetchall()]
        journals = self.list_journals(limit=5000)
        posted_invoice_ids = {j["source_id"] for j in journals if j["source_type"] == "maintenance_invoice"}
        for invoice in verified_unposted:
            if invoice["invoice_id"] not in posted_invoice_ids:
                invoice_issues.append({"invoice_id": invoice["invoice_id"], "issue": "verified_not_posted_or_reconciled", "total_minor": invoice["total_minor"]})
        trip_reports = [self.trip_reconciliation(t["trip_id"]) for t in self.list_trips()]
        return {
            "trial_balance": trial,
            "invoice_issues": invoice_issues,
            "trip_reconciliation_exception_count": sum(1 for t in trip_reports if t["human_review_required"]),
            "trip_reconciliation": trip_reports,
            "verified_fuel_record_count": len(verified_fuel_unrecorded),
            "unknowns": ["unverified_source", "conductor_revenue", "payment", "allocation", "period", "external_accounting"],
            "human_review_required": bool(invoice_issues or trip_reports or not trial["balanced"]),
            "no_silent_correction": True,
        }

    # ---------- reports + append-only correction + review ----------
    def save_report(self, *, report_type: str, scope_type: str, scope_id: str | None, payload: dict[str, Any], evidence_ids: list[str] | None = None, source_event_ids: list[str] | None = None) -> dict[str, Any]:
        report_id = new_id("report")
        with self._lock, self.connect() as conn:
            version_row = conn.execute("SELECT COALESCE(MAX(version),0)+1 AS version FROM reports WHERE report_type=? AND scope_type=? AND scope_id IS ?", (report_type, scope_type, scope_id)).fetchone()
            version = int(version_row["version"]) if version_row else 1
            conn.execute(
                """
                INSERT INTO reports(report_id,report_type,scope_type,scope_id,generated_at,version,payload_json,evidence_json,source_event_ids_json,review_status)
                VALUES(?,?,?,?,?,?,?,?,?,?)
                """,
                (report_id, report_type, scope_type, scope_id, utc_now(), version, json.dumps(payload, default=str), json.dumps(evidence_ids or []), json.dumps(source_event_ids or []), "draft"),
            )
        return self.get_report(report_id)

    def get_report(self, report_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM reports WHERE report_id=?", (report_id,)).fetchone()
        if not row:
            raise KeyError("report not found")
        return _json_fields(dict(row), ["payload_json", "evidence_json", "source_event_ids_json", "corrections_json"])

    def list_reports(self, *, report_type: str | None = None, scope_type: str | None = None, scope_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        query = "SELECT * FROM reports WHERE 1=1"
        params: list[Any] = []
        if report_type:
            query += " AND report_type=?"
            params.append(report_type)
        if scope_type:
            query += " AND scope_type=?"
            params.append(scope_type)
        if scope_id is not None:
            query += " AND scope_id IS ?"
            params.append(scope_id)
        query += " ORDER BY version DESC LIMIT ?"
        params.append(min(max(limit, 1), 1000))
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [_json_fields(dict(row), ["payload_json", "evidence_json", "source_event_ids_json", "corrections_json"]) for row in rows]

    def review_report(self, report_id: str, *, action: str, reviewer: str, corrections: list[dict[str, Any]] | None = None, note: str | None = None) -> dict[str, Any]:
        """Append a reviewed report version; original report + source + correction remain intact."""
        current = self.get_report(report_id)
        if action not in {"accept", "reject", "correct", "defer", "approve_final", "add_investigation_finding"}:
            raise ValueError("invalid review action")
        new_status = {"accept": "human_reviewed", "reject": "rejected", "correct": "corrected_draft", "defer": "deferred", "approve_final": "final", "add_investigation_finding": "human_reviewed"}[action]
        existing_corrections = current.get("corrections", []) or current.get("corrections_json", [])
        if isinstance(existing_corrections, str):
            existing_corrections = json.loads(existing_corrections)
        appended = list(existing_corrections)
        for correction in corrections or []:
            appended.append({**correction, "reviewer": reviewer, "created_at": utc_now(), "reason": correction.get("reason") or note or "human correction", "original_preserved": True})

        new_report_id = new_id("report")
        with self._lock, self.connect() as conn:
            raw = conn.execute("SELECT * FROM reports WHERE report_id=?", (report_id,)).fetchone()
            if not raw:
                raise KeyError("report not found")
            version_query = "SELECT COALESCE(MAX(version),0)+1 AS version FROM reports WHERE report_type=? AND scope_type=? AND scope_id IS ?"
            version_row = conn.execute(version_query, (raw["report_type"], raw["scope_type"], raw["scope_id"])).fetchone()
            version = int(version_row["version"]) if version_row else int(raw["version"]) + 1
            conn.execute(
                """
                INSERT INTO reports(
                    report_id,report_type,scope_type,scope_id,generated_at,version,payload_json,
                    evidence_json,review_status,reviewed_by,corrections_json,source_event_ids_json,
                    model_version,prompt_version,schema_version,policy_version
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    new_report_id,
                    raw["report_type"],
                    raw["scope_type"],
                    raw["scope_id"],
                    utc_now(),
                    version,
                    raw["payload_json"],
                    raw["evidence_json"],
                    new_status,
                    reviewer,
                    json.dumps(appended),
                    raw["source_event_ids_json"],
                    raw["model_version"],
                    raw["prompt_version"],
                    raw["schema_version"],
                    raw["policy_version"],
                ),
            )
        self.audit("ai.report_reviewed", actor=reviewer, payload={"report_id": new_report_id, "previous_report_id": report_id, "action": action, "note": note, "corrections_added": len(corrections or [])})
        return self.get_report(new_report_id)

    # ---------- signed immutable report snapshots ----------
    def sign_report_snapshot(
        self,
        *,
        report_id: str,
        version: int | None = None,
        signing_key_id: str | None = None,
        actor: str = "system",
    ) -> dict[str, Any]:
        """Create a signed immutable snapshot of a report version.

        The payload is canonicalised (sorted keys), hashed with SHA-256, and
        signed with HMAC-SHA256. Snapshots are immutable: update/delete triggers
        on report_snapshots reject any modification.
        """
        import hashlib
        import hmac

        current = self.get_report(report_id)
        if version is None:
            version = int(current["version"])
        # Re-fetch the specific version.
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM reports WHERE report_id=? AND version=?",
                (report_id, version),
            ).fetchone()
        if not row:
            raise KeyError(f"report {report_id} version {version} not found")
        row_dict = _json_fields(dict(row), ["payload_json", "evidence_json", "source_event_ids_json", "corrections_json"])

        canonical = json.dumps(row_dict.get("payload_json", row_dict), sort_keys=True, separators=(",", ":"))
        payload_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

        signing_key_id = signing_key_id or "sandbox-default"
        secret = self._secret
        signature = hmac.new(secret, canonical.encode("utf-8"), hashlib.sha256).hexdigest()
        snapshot_id = new_id("snapshot")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO report_snapshots(
                    snapshot_id,report_id,report_version,payload_hash,signature,
                    signing_key_id,signed_at,created_at
                ) VALUES(?,?,?,?,?,?,?,?)
                """,
                (snapshot_id, report_id, version, payload_hash, signature,
                 signing_key_id, now, now),
            )
        self.audit(
            "ai.report_snapshot_signed",
            actor=actor,
            payload={"snapshot_id": snapshot_id, "report_id": report_id, "report_version": version, "signing_key_id": signing_key_id},
        )
        return {
            "snapshot_id": snapshot_id,
            "report_id": report_id,
            "report_version": version,
            "payload_hash": payload_hash,
            "signature": signature,
            "signing_key_id": signing_key_id,
            "signed_at": now,
        }

    def verify_report_snapshot(self, snapshot_id: str) -> dict[str, Any]:
        """Verify a snapshot's HMAC signature. Returns valid: true/false."""
        import hashlib
        import hmac

        with self.connect() as conn:
            row = conn.execute("SELECT * FROM report_snapshots WHERE snapshot_id=?", (snapshot_id,)).fetchone()
        if not row:
            raise KeyError("snapshot not found")
        row = dict(row)

        # Recompute hash from the stored report payload at that version.
        with self.connect() as conn:
            report_row = conn.execute(
                "SELECT * FROM reports WHERE report_id=? AND version=?",
                (row["report_id"], row["report_version"]),
            ).fetchone()
        if not report_row:
            raise KeyError(f"report {row['report_id']} version {row['report_version']} not found")
        report_dict = _json_fields(dict(report_row), ["payload_json", "evidence_json", "source_event_ids_json", "corrections_json"])

        canonical = json.dumps(report_dict.get("payload_json", report_dict), sort_keys=True, separators=(",", ":"))
        expected = hmac.new(self._secret, canonical.encode("utf-8"), hashlib.sha256).hexdigest()
        valid = hmac.compare_digest(expected, row["signature"])
        return {
            "snapshot_id": snapshot_id,
            "report_id": row["report_id"],
            "report_version": row["report_version"],
            "valid": valid,
            "signing_key_id": row["signing_key_id"],
            "signed_at": row["signed_at"],
            "payload_hash": row["payload_hash"],
        }

    def list_report_snapshots(self, report_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM report_snapshots WHERE report_id=? ORDER BY report_version, created_at",
                (report_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    # ---------- conditional scheduled reservation + sandbox payment + QR ----------
    def create_scheduled_trip(
        self,
        *,
        vehicle_id: str,
        route_name: str | None = None,
        scheduled_start: str,
        scheduled_end: str,
        capacity: int,
        fare_minor: int,
        currency: str = CURRENCY,
        trip_id: str | None = None,
        origin: str | None = None,
        destination: str | None = None,
        bus_type: str | None = None,
        trip_code: str | None = None,
        operator: str | None = None,
        amenities: list[str] | None = None,
    ) -> dict[str, Any]:
        self.get_vehicle(vehicle_id)
        require_non_negative(capacity, "capacity")
        require_minor_unit(fare_minor, "fare_minor")
        trip_id = trip_id or new_id("scheduled-trip")
        origin = origin or ""
        destination = destination or ""
        derived_route = route_name or (origin + " to " + destination if origin or destination else trip_id)
        trip_code = trip_code or trip_id[:12].upper()
        with self._lock, self.connect() as conn:
            conn.execute(
                """
                INSERT INTO scheduled_trips(
                    trip_id,vehicle_id,route_name,scheduled_start,scheduled_end,capacity,fare_minor,currency,
                    created_at,origin,destination,bus_type,trip_code,operator,amenities_json
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    trip_id,
                    vehicle_id,
                    derived_route,
                    scheduled_start,
                    scheduled_end,
                    capacity,
                    fare_minor,
                    currency,
                    utc_now(),
                    origin,
                    destination,
                    bus_type,
                    trip_code,
                    operator,
                    json.dumps(amenities or []),
                ),
            )
        return {
            "trip_id": trip_id,
            "vehicle_id": vehicle_id,
            "route_name": derived_route,
            "scheduled_start": scheduled_start,
            "scheduled_end": scheduled_end,
            "capacity": capacity,
            "fare_minor": fare_minor,
            "currency": currency,
            "origin": origin,
            "destination": destination,
            "bus_type": bus_type,
            "trip_code": trip_code,
            "operator": operator,
            "amenities": amenities or [],
        }

    def list_scheduled_trips(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM scheduled_trips ORDER BY scheduled_start").fetchall()
        output = []
        for row in rows:
            item = _json_fields(dict(row), ["amenities_json"])
            item.pop("amenities_json", None)
            output.append(item)
        return output

    def live_buses_for_scheduled_trip(self, scheduled_trip_id: str) -> dict[str, Any]:
        """Live bus positions for active trips linked to one scheduled trip (a route).

        Location comes only from recorded GPS events; a bus without a recorded position
        stays unknown and is never placed on the map at an invented point.
        """
        with self.connect() as conn:
            scheduled = conn.execute("SELECT * FROM scheduled_trips WHERE trip_id=?", (scheduled_trip_id,)).fetchone()
            if not scheduled:
                raise KeyError("scheduled trip not found")
            rows = conn.execute(
                """
                SELECT t.trip_id, t.vehicle_id, t.conductor_id, t.route_name, t.status, t.started_at,
                       v.bus_number, v.plate_number,
                       l.latitude, l.longitude, l.timestamp AS location_at,
                       l.accuracy_meters, l.speed_meters_per_second, l.heading_degrees
                FROM trips t
                LEFT JOIN vehicles v ON v.vehicle_id = t.vehicle_id
                LEFT JOIN vehicle_current_location l ON l.vehicle_id = t.vehicle_id
                WHERE t.scheduled_trip_id=? AND t.status='active'
                ORDER BY t.started_at DESC
                """,
                (scheduled_trip_id,),
            ).fetchall()
            # Route speed history from recorded GPS only; NULL when no samples exist.
            speed_row = conn.execute(
                """
                SELECT AVG(le.speed_meters_per_second) AS avg_speed, COUNT(*) AS samples
                FROM location_events le
                JOIN trips t ON t.trip_id = le.trip_id
                WHERE le.speed_meters_per_second IS NOT NULL AND le.speed_meters_per_second > 1
                  AND (t.scheduled_trip_id = ? OR (t.scheduled_trip_id IS NULL AND t.route_name = ?))
                """,
                (scheduled_trip_id, scheduled["route_name"]),
            ).fetchone()
        buses: list[dict[str, Any]] = []
        unknowns: list[str] = []
        for row in rows:
            item = dict(row)
            has_location = item.get("latitude") is not None and item.get("longitude") is not None
            label = item.get("bus_number") or item.get("vehicle_id")
            if not has_location:
                unknowns.append(f"location_not_recorded: {label}")
            buses.append(
                {
                    "trip_id": item["trip_id"],
                    "vehicle_id": item["vehicle_id"],
                    "bus_number": item.get("bus_number"),
                    "plate_number": item.get("plate_number"),
                    "conductor_id": item.get("conductor_id"),
                    "route_name": item.get("route_name"),
                    "started_at": item.get("started_at"),
                    "location": (
                        {
                            "latitude": item.get("latitude"),
                            "longitude": item.get("longitude"),
                            "recorded_at": item.get("location_at"),
                            "accuracy_meters": item.get("accuracy_meters"),
                            "speed_meters_per_second": item.get("speed_meters_per_second"),
                            "heading_degrees": item.get("heading_degrees"),
                            "source": "gps_recorded",
                        }
                        if has_location
                        else None
                    ),
                }
            )
        return {
            "scheduled_trip_id": scheduled_trip_id,
            "route_name": scheduled["route_name"],
            "origin": scheduled["origin"],
            "destination": scheduled["destination"],
            "scheduled_start": scheduled["scheduled_start"],
            "buses": buses,
            "bus_count": len(buses),
            "located_count": sum(1 for bus in buses if bus["location"]),
            "historical_average_speed_mps": round(speed_row["avg_speed"], 2) if speed_row and speed_row["avg_speed"] is not None else None,
            "historical_speed_samples": int(speed_row["samples"] or 0) if speed_row else 0,
            "unknowns": unknowns,
            "server_authoritative": True,
            "no_location_invented": True,
        }

    def search_scheduled_trips(
        self,
        *,
        origin: str = "",
        destination: str = "",
        date: str | None = None,
        hide_fully_booked: bool = False,
    ) -> list[dict[str, Any]]:
        trips = self.list_scheduled_trips()
        origin_key = normalize_alias(origin)
        destination_key = normalize_alias(destination)
        date_key = (date or "")[:10]
        results: list[dict[str, Any]] = []
        for trip in trips:
            trip_origin = trip.get("origin") or ""
            trip_destination = trip.get("destination") or ""
            if origin_key and origin_key not in normalize_alias(trip_origin):
                continue
            if destination_key and destination_key not in normalize_alias(trip_destination):
                continue
            if date_key:
                scheduled_date = str(trip.get("scheduled_start") or "")[:10]
                if scheduled_date != date_key:
                    continue
            availability = self.seat_availability(trip["trip_id"])
            trip["available_seats"] = availability["available_seats"]
            trip["unavailable_seats"] = availability["unavailable_seats"]
            trip["seats_left"] = len(availability["available_seats"])
            trip["capacity"] = availability["capacity"]
            if hide_fully_booked and trip["seats_left"] == 0:
                continue
            results.append(trip)
        return results

    def seat_availability(self, trip_id: str) -> dict[str, Any]:
        self._expire_holds()
        with self.connect() as conn:
            trip = conn.execute("SELECT * FROM scheduled_trips WHERE trip_id=?", (trip_id,)).fetchone()
            if not trip:
                raise KeyError("scheduled trip not found")
            active_states = ",".join("?" for _ in ACTIVE_RESERVATION_STATES)
            rows = conn.execute(
                f"SELECT seat_number FROM reservations WHERE trip_id=? AND status IN ({active_states})",
                (trip_id, *ACTIVE_RESERVATION_STATES),
            ).fetchall()
        unavailable = sorted(int(row["seat_number"]) for row in rows)
        capacity = int(trip["capacity"])
        available = [seat for seat in range(1, capacity + 1) if seat not in unavailable]
        return {"trip_id": trip_id, "capacity": capacity, "unavailable_seats": unavailable, "available_seats": available, "server_authoritative": True}

    def hold_reservation(
        self,
        *,
        trip_id: str,
        customer_name: str,
        seat_number: int,
        customer_contact: str | None = None,
        reservation_id: str | None = None,
        hold_minutes: int = 10,
        pickup: str | None = None,
        dropoff: str | None = None,
        passenger_count: int = 1,
    ) -> dict[str, Any]:
        if not customer_name.strip():
            raise ValueError("customer_name required")
        if not isinstance(seat_number, int) or seat_number < 1:
            raise ValueError("seat_number must be positive integer")
        self._expire_holds()
        reservation_id = reservation_id or new_id("reservation")
        now = datetime.now(timezone.utc)
        hold_expires_at = (now + timedelta(minutes=max(1, hold_minutes))).isoformat()
        with self._lock, self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                trip = conn.execute("SELECT * FROM scheduled_trips WHERE trip_id=?", (trip_id,)).fetchone()
                if not trip:
                    raise KeyError("scheduled trip not found")
                if seat_number > int(trip["capacity"]):
                    raise ValueError("seat_out_of_range")
                active_states = ",".join("?" for _ in ACTIVE_RESERVATION_STATES)
                conflict = conn.execute(
                    f"SELECT reservation_id FROM reservations WHERE trip_id=? AND seat_number=? AND status IN ({active_states}) LIMIT 1",
                    (trip_id, seat_number, *ACTIVE_RESERVATION_STATES),
                ).fetchone()
                if conflict:
                    raise ValueError("seat_unavailable")
                conn.execute(
                    """
                    INSERT INTO reservations(
                        reservation_id,trip_id,customer_name,customer_contact,seat_number,status,
                        hold_expires_at,price_minor,currency,created_at,pickup,dropoff,passenger_count
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        reservation_id,
                        trip_id,
                        customer_name.strip(),
                        customer_contact,
                        seat_number,
                        "held",
                        hold_expires_at,
                        trip["fare_minor"],
                        trip["currency"],
                        utc_now(),
                        pickup or trip["origin"] if "origin" in trip.keys() else pickup,
                        dropoff or trip["destination"] if "destination" in trip.keys() else dropoff,
                        max(1, int(passenger_count)),
                    ),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return self.get_reservation(reservation_id)

    def _expire_holds(self) -> None:
        with self._lock, self.connect() as conn:
            conn.execute("UPDATE reservations SET status='expired' WHERE status='held' AND hold_expires_at<?", (utc_now(),))

    def get_reservation(self, reservation_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM reservations WHERE reservation_id=?", (reservation_id,)).fetchone()
        if not row:
            raise KeyError("reservation not found")
        result = dict(row)
        result["booking_reference"] = booking_reference(result["reservation_id"])
        return result

    def find_reservations(self, query: str) -> list[dict[str, Any]]:
        """Find bookings by short reference, reservation ID, ticket ID, passenger name, or contact."""
        self._expire_holds()
        q = (query or "").strip().lower()
        if not q:
            return []
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM reservations ORDER BY created_at DESC").fetchall()
            tickets = {row["reservation_id"]: row for row in conn.execute("SELECT * FROM tickets").fetchall()}
        matches: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["booking_reference"] = booking_reference(item["reservation_id"])
            ticket = tickets.get(item["reservation_id"])
            ticket_id = (ticket["ticket_id"] if ticket else "").lower()
            reference = item["booking_reference"].lower()
            reservation = item["reservation_id"].lower()
            name = (item.get("customer_name") or "").lower()
            contact = (item.get("customer_contact") or "").lower()
            if (
                q == reference
                or q == reservation
                or (ticket_id and q == ticket_id)
                or (len(q) >= 2 and q in name)
                or (contact and q == contact)
                or (len(q) >= 6 and (
                    reservation.startswith(q)
                    or reference.startswith(q)
                    or (ticket_id and ticket_id.startswith(q))
                ))
            ):
                matches.append(item)
        return matches

    def list_reservations(self, *, trip_id: str | None = None, customer_name: str | None = None) -> list[dict[str, Any]]:
        self._expire_holds()
        query = "SELECT * FROM reservations WHERE 1=1"
        params: list[Any] = []
        if trip_id:
            query += " AND trip_id=?"
            params.append(trip_id)
        if customer_name:
            query += " AND customer_name=?"
            params.append(customer_name)
        query += " ORDER BY created_at DESC"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        results = []
        for row in rows:
            item = dict(row)
            item["booking_reference"] = booking_reference(item["reservation_id"])
            results.append(item)
        return results

    def pay_reservation(self, reservation_id: str, *, payment_reference: str, idempotency_key: str | None = None, amount_minor: int | None = None, currency: str | None = None) -> dict[str, Any]:
        """Sandbox payment verification adapter; no real provider or card data."""
        reservation = self.get_reservation(reservation_id)
        if reservation["status"] == "confirmed" and reservation["payment_status"] == "paid":
            return self.reservation_with_ticket(reservation_id)
        if reservation["status"] != "held":
            raise ValueError("reservation_not_payable")
        if reservation["hold_expires_at"] and reservation["hold_expires_at"] < utc_now():
            raise ValueError("hold_expired")
        if amount_minor is not None and amount_minor != reservation["price_minor"]:
            raise ValueError("payment_amount_mismatch")
        if currency is not None and currency != reservation["currency"]:
            raise ValueError("payment_currency_mismatch")
        if not payment_reference.startswith("sandbox-"):
            raise ValueError("sandbox_payment_reference_required")

        key = idempotency_key or payment_reference
        payment_id = new_id("payment")
        credential = self._qr_credential(reservation_id, version=1)
        ticket_id = new_id("ticket")
        now = utc_now()
        with self._lock, self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                # Re-check state inside the write transaction so two concurrent
                # payments cannot both pass the checks and double-charge.
                fresh = conn.execute("SELECT * FROM reservations WHERE reservation_id=?", (reservation_id,)).fetchone()
                if fresh is None:
                    raise KeyError("reservation not found")
                already_paid = fresh["status"] == "confirmed" and fresh["payment_status"] == "paid"
                duplicate = conn.execute(
                    "SELECT 1 FROM payments WHERE idempotency_key=? OR provider_payment_id=? LIMIT 1",
                    (key, payment_reference),
                ).fetchone()
                if not already_paid and not duplicate:
                    if fresh["status"] != "held":
                        raise ValueError("reservation_not_payable")
                    if fresh["hold_expires_at"] and fresh["hold_expires_at"] < utc_now():
                        raise ValueError("hold_expired")
                    conn.execute(
                        "INSERT INTO payments(payment_id,reservation_id,provider,provider_payment_id,amount_minor,currency,status,idempotency_key,created_at,paid_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (payment_id, reservation_id, "sandbox", payment_reference, fresh["price_minor"], fresh["currency"], "succeeded", key, now, now),
                    )
                    conn.execute("UPDATE reservations SET status='confirmed',payment_status='paid',payment_reference=?,confirmed_at=? WHERE reservation_id=?", (payment_reference, now, reservation_id))
                    conn.execute("INSERT INTO tickets(ticket_id,reservation_id,trip_id,seat_number,credential,status,issued_at) VALUES(?,?,?,?,?,?,?)", (ticket_id, reservation_id, fresh["trip_id"], fresh["seat_number"], credential, "valid", now))
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        self.audit("payment.succeeded", payload={"reservation_id": reservation_id, "payment_id": payment_id, "amount_minor": reservation["price_minor"], "provider": "sandbox"})
        self.audit("ticket.issued", payload={"reservation_id": reservation_id, "ticket_id": ticket_id, "seat_number": reservation["seat_number"]})
        try:
            self.post_journal(
                source_type="scheduled_payment",
                source_id=payment_id,
                event_type="payment.succeeded",
                lines=[
                    {"account": "payment_gateway_clearing", "debit_minor": reservation["price_minor"], "trip_id": reservation["trip_id"]},
                    {"account": "passenger_revenue", "credit_minor": reservation["price_minor"], "trip_id": reservation["trip_id"]},
                ],
                created_by="sandbox-payment",
                correlation_id=reservation_id,
                source_event_id=payment_id,
                currency=reservation["currency"],
            )
        except ValueError:
            # Reconciliation can recover; payment + ticket aren't silently rolled back.
            self.audit("finance.reconciliation_exception", payload={"reservation_id": reservation_id, "payment_id": payment_id, "reason": "ledger_posting_failed"})
        return self.reservation_with_ticket(reservation_id)

    def reservation_with_ticket(self, reservation_id: str) -> dict[str, Any]:
        reservation = self.get_reservation(reservation_id)
        with self.connect() as conn:
            ticket = conn.execute("SELECT * FROM tickets WHERE reservation_id=?", (reservation_id,)).fetchone()
        return {**reservation, "ticket": dict(ticket) if ticket else None}

    def _qr_credential(self, reservation_id: str, *, version: int) -> str:
        random = secrets.token_urlsafe(18)
        payload = f"{reservation_id}.{version}.{random}"
        signature = hmac.new(self._secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return payload + "." + signature

    def verify_ticket_credential(self, credential: str) -> tuple[bool, str | None]:
        parts = credential.split(".")
        if len(parts) != 4:
            return False, "malformed"
        reservation_id, version, random, supplied_signature = parts
        payload = ".".join(parts[:3])
        expected = hmac.new(self._secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, supplied_signature):
            return False, "invalid_signature"
        with self.connect() as conn:
            ticket = conn.execute("SELECT * FROM tickets WHERE reservation_id=?", (reservation_id,)).fetchone()
        if not ticket:
            return False, "not_found"
        if int(version) != int(ticket["version"]):
            return False, "wrong_version"
        if ticket["credential"] != credential:
            return False, "superseded_credential"
        if ticket["status"] == "used":
            return False, "already_used"
        if ticket["status"] != "valid":
            return False, ticket["status"]
        return True, None

    def scan_ticket(self, *, credential: str, scan_event_id: str, trip_id: str | None = None, scan_type: str = "check_in", scan_timestamp: str | None = None) -> dict[str, Any]:
        # scan_event_id is deduplicated in events.
        if not scan_event_id:
            raise ValueError("scan_event_id required")
        with self.connect() as conn:
            prior = conn.execute("SELECT * FROM events WHERE event_id=?", (scan_event_id,)).fetchone()
            if prior:
                return {"accepted": True, "duplicate": True, "result": "duplicate_retry"}
        valid, reason = self.verify_ticket_credential(credential)
        accepted = False
        if not valid:
            result = reason or "rejected"
        else:
            with self.connect() as conn:
                ticket = conn.execute("SELECT * FROM tickets WHERE credential=?", (credential,)).fetchone()
            if trip_id and ticket and trip_id != ticket["trip_id"]:
                # A conductor runs an operational trip that may be linked to the
                # scheduled trip the ticket was sold on; accept the scan when linked.
                with self.connect() as conn:
                    op_trip = conn.execute("SELECT scheduled_trip_id FROM trips WHERE trip_id=?", (trip_id,)).fetchone()
                if not (op_trip and op_trip["scheduled_trip_id"] == ticket["trip_id"]):
                    result = "wrong_trip"
                else:
                    accepted = True
                    result = "accepted"
                    if scan_type == "check_in":
                        if ticket["checked_in_at"]:
                            accepted = False
                            result = "already_checked_in"
                        else:
                            with self._lock, self.connect() as conn:
                                conn.execute("UPDATE tickets SET checked_in_at=? WHERE ticket_id=?", (scan_timestamp or utc_now(), ticket["ticket_id"]))
                                conn.execute("UPDATE reservations SET status='checked_in' WHERE reservation_id=? AND status='confirmed'", (ticket["reservation_id"],))
            else:
                accepted = True
                result = "accepted"
                if scan_type == "check_in":
                    if ticket and ticket["checked_in_at"]:
                        accepted = False
                        result = "already_checked_in"
                    else:
                        with self._lock, self.connect() as conn:
                            conn.execute("UPDATE tickets SET checked_in_at=? WHERE ticket_id=?", (scan_timestamp or utc_now(), ticket["ticket_id"] if ticket else ""))
                            conn.execute("UPDATE reservations SET status='checked_in' WHERE reservation_id=? AND status='confirmed'", (ticket["reservation_id"] if ticket else "",))
                elif scan_type == "use":
                    with self._lock, self.connect() as conn:
                        conn.execute("UPDATE tickets SET status='used' WHERE ticket_id=?", (ticket["ticket_id"] if ticket else "",))
                        conn.execute("UPDATE reservations SET status='completed' WHERE reservation_id=?", (ticket["reservation_id"] if ticket else "",))
        self.append_event(
            "ticket.scan",
            event_id=scan_event_id,
            occurred_at=scan_timestamp or utc_now(),
            source="android_qr_scan",
            trip_id=trip_id,
            payload={"accepted": accepted, "result": result, "scan_type": scan_type, "credential_presented": bool(credential)},
            raw={"scan_event_id": scan_event_id, "scan_type": scan_type, "trip_id": trip_id},  # raw credential intentionally omitted
            actor_type="user",
            actor_id="scanner",
        )
        return {"accepted": accepted, "result": result, "scan_event_id": scan_event_id}

    def cancel_reservation(self, reservation_id: str, *, reason: str, actor: str, refund: bool = True) -> dict[str, Any]:
        reservation = self.get_reservation(reservation_id)
        if reservation["status"] in {"cancelled", "refunded"}:
            return reservation
        with self._lock, self.connect() as conn:
            conn.execute("UPDATE reservations SET status='cancelled',cancelled_at=?,refund_status=? WHERE reservation_id=?", (utc_now(), "refund_pending" if refund else "no_refund_policy", reservation_id))
            conn.execute("UPDATE tickets SET status='cancelled',cancelled_at=? WHERE reservation_id=?", (utc_now(), reservation_id))
        if reservation["payment_status"] == "paid" and refund:
            with self._lock, self.connect() as conn:
                payment = conn.execute("SELECT * FROM payments WHERE reservation_id=? AND status='succeeded' LIMIT 1", (reservation_id,)).fetchone()
            if payment:
                reversal = self.reverse_journal(self._find_journal_id(source_type="scheduled_payment", source_id=payment["payment_id"]), reversal_reason=reason, created_by=actor) if self._find_journal_id(source_type="scheduled_payment", source_id=payment["payment_id"]) else None
                with self._lock, self.connect() as conn:
                    conn.execute("UPDATE payments SET status='refunded',refunded_at=? WHERE payment_id=?", (utc_now(), payment["payment_id"]))
                    conn.execute("UPDATE reservations SET payment_status='refunded',status='refunded',refund_status='refunded' WHERE reservation_id=?", (reservation_id,))
                self.audit("payment.refunded", actor=actor, payload={"reservation_id": reservation_id, "reversal_journal_id": reversal["journal_id"] if reversal else None, "reason": reason})
        self.audit("reservation.cancelled", actor=actor, payload={"reservation_id": reservation_id, "reason": reason, "refund": refund})
        return self.get_reservation(reservation_id)

    def _find_journal_id(self, *, source_type: str, source_id: str) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT journal_id FROM journals WHERE source_type=? AND source_id=? LIMIT 1", (source_type, source_id)).fetchone()
        return row["journal_id"] if row else None

    def reissue_ticket(self, reservation_id: str, *, actor: str) -> dict[str, Any]:
        reservation = self.get_reservation(reservation_id)
        if reservation["status"] not in {"confirmed", "checked_in", "completed"}:
            raise ValueError("reservation_not_eligible")
        with self._lock, self.connect() as conn:
            ticket = conn.execute("SELECT * FROM tickets WHERE reservation_id=?", (reservation_id,)).fetchone()
            if not ticket:
                raise KeyError("ticket not found")
            version = int(ticket["version"]) + 1
            credential = self._qr_credential(reservation_id, version=version)
            conn.execute("UPDATE tickets SET credential=?,version=?,status='valid',checked_in_at=NULL WHERE ticket_id=?", (credential, version, ticket["ticket_id"]))
            conn.execute("UPDATE reservations SET status='confirmed' WHERE reservation_id=? AND status='checked_in'", (reservation_id,))
        self.audit("ticket.reissued", actor=actor, payload={"reservation_id": reservation_id, "version": version})
        return self.reservation_with_ticket(reservation_id)

    def mark_no_show(self, reservation_id: str, *, actor: str) -> dict[str, Any]:
        reservation = self.get_reservation(reservation_id)
        if reservation["status"] != "confirmed":
            raise ValueError("only_confirmed_reservation_can_be_no_show")
        with self._lock, self.connect() as conn:
            conn.execute("UPDATE reservations SET status='no_show',no_show=1 WHERE reservation_id=?", (reservation_id,))
            conn.execute("UPDATE tickets SET status='expired' WHERE reservation_id=? AND status='valid'", (reservation_id,))
        self.audit("reservation.no_show", actor=actor, payload={"reservation_id": reservation_id})
        return self.get_reservation(reservation_id)

    def record_walk_on(self, *, trip_id: str, paying: int = 1, revenue_minor: int | None = None, actor: str = "conductor-test") -> dict[str, Any]:
        require_non_negative(paying, "paying")
        if revenue_minor is not None:
            require_minor_unit(revenue_minor, "revenue_minor")
        self.audit("conductor.walk_on", actor=actor, payload={"trip_id": trip_id, "paying": paying, "revenue_minor": revenue_minor}, trip_id=trip_id)
        return {"trip_id": trip_id, "walk_on": paying, "revenue_minor": revenue_minor, "recorded": True}

    def _scalar(self, query: str) -> Any:
        with self.connect() as conn:
            row = conn.execute(query).fetchone()
        return list(row)[0] if row else None


# ---------- helpers ----------

def require_non_negative(value: Any, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{name} must be non-negative integer")
    return value


def _event_dict(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    result["payload"] = json.loads(result.pop("payload_json") or "{}")
    raw = result.pop("raw_json", None)
    result["raw"] = json.loads(raw) if raw else None
    return result


def _stopover_dict(row: sqlite3.Row) -> dict[str, Any]:
    result = dict(row)
    result["evidence_ids"] = json.loads(result.pop("evidence_json") or "[]")
    result["conductor_confirmed"] = bool(result.get("conductor_confirmed"))
    result["revenue_recorded"] = bool(result.get("revenue_recorded"))
    result["revenue_verified"] = bool(result.get("revenue_verified"))
    result["counts_recorded"] = bool(result.get("counts_recorded"))
    return result


def _json_fields(row: dict[str, Any], fields: list[str]) -> dict[str, Any]:
    for field in fields:
        value = row.get(field)
        if isinstance(value, str):
            try:
                parsed = json.loads(value or ("[]" if field.endswith("_json") else "{}"))
                if field == "payload_json":
                    row["payload"] = parsed
                elif field == "evidence_json":
                    row["evidence_ids"] = parsed
                elif field == "source_event_ids_json":
                    row["source_event_ids"] = parsed
                elif field == "corrections_json":
                    row["corrections"] = parsed
                elif field == "parts_json":
                    row["parts"] = parsed
                else:
                    row[field.removesuffix("_json")] = parsed
            except json.JSONDecodeError:
                row[field.removesuffix("_json")] = value
    return row


def _sum_ints(values: Iterable[Any]) -> int | None:
    known = [v for v in values if isinstance(v, int) and v >= 0]
    return sum(known) if known else None


def _sum_floats(values: Iterable[Any]) -> float | None:
    known = [float(v) for v in values if v is not None]
    return sum(known) if known else None
