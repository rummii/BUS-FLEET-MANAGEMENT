from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field, field_validator

from .domain import COMPONENT_TYPES, STOPOVER_TYPES, parse_timestamp
from .store import (
    ASSIGNMENT_TYPES,
    AVAILABILITY_STATUSES,
    BUS_TYPES,
    CAMERA_DIRECTIONS,
    CAMERA_POSITIONS,
    CAMERA_STATUSES,
    CAMERA_STREAM_TYPES,
    CREW_DUTY_ROLES,
    CREW_POSITIONS,
    CREW_STATUSES,
    CERT_STATUSES,
    CERT_TYPES,
    EMPLOYMENT_TYPES,
    MAINTENANCE_PLAN_TYPES,
    NVR_STATUSES,
    REMINDER_STATUSES,
    REMINDER_TYPES,
    STAFF_ROLES,
    STAFF_STATUSES,
)


def _validated_timestamp(value: str | None, field_label: str) -> str | None:
    if value is None:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        parse_timestamp(text)
    except (TypeError, ValueError):
        raise ValueError(
            f"{field_label} must be a date or ISO timestamp, for example 2026-12-17 or 2026-12-17T08:00:00Z"
        )
    return text


class VehicleIn(BaseModel):
    bus_number: str = Field(min_length=1, max_length=80)
    vehicle_id: str | None = None
    plate_number: str | None = None
    fleet_number: str | None = None
    capacity: int = Field(default=30, ge=0, le=500)
    vehicle_model: str | None = None
    fuel_type: str | None = None


class VehicleStatusIn(BaseModel):
    status: str


class StaffIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    role: str = "conductor"
    employee_number: str | None = Field(default=None, max_length=60)
    phone: str | None = Field(default=None, max_length=40)
    license_number: str | None = Field(default=None, max_length=60)
    employment_type: str = Field(default="full_time", max_length=30)
    hire_date: str | None = None
    base_depot: str | None = Field(default=None, max_length=80)
    hourly_rate_minor: int | None = Field(default=None, ge=0)

    @field_validator("role")
    @classmethod
    def valid_role(cls, value: str) -> str:
        if value not in STAFF_ROLES:
            raise ValueError("invalid staff role")
        return value

    @field_validator("employment_type")
    @classmethod
    def valid_employment_type(cls, value: str) -> str:
        if value not in EMPLOYMENT_TYPES:
            raise ValueError("invalid employment_type")
        return value


class StaffStatusIn(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def valid_status(cls, value: str) -> str:
        if value not in STAFF_STATUSES:
            raise ValueError("invalid staff status")
        return value


class StaffCertIn(BaseModel):
    cert_type: str
    cert_number: str | None = Field(default=None, max_length=60)
    issued_at: str | None = None
    expires_at: str | None = None
    issuing_authority: str | None = Field(default=None, max_length=100)
    status: str = "active"
    notes: str | None = None

    @field_validator("cert_type")
    @classmethod
    def valid_cert_type(cls, value: str) -> str:
        if value not in CERT_TYPES:
            raise ValueError("invalid cert_type")
        return value

    @field_validator("status")
    @classmethod
    def valid_cert_status(cls, value: str) -> str:
        if value not in CERT_STATUSES:
            raise ValueError("invalid certification status")
        return value


class StaffCertStatusIn(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def valid_cert_status2(cls, value: str) -> str:
        if value not in CERT_STATUSES:
            raise ValueError("invalid certification status")
        return value


class AssignmentIn(BaseModel):
    trip_id: str
    vehicle_id: str
    conductor_id: str | None = None
    driver_id: str | None = None
    assignment_type: str = "scheduled"
    notes: str | None = None

    @field_validator("assignment_type")
    @classmethod
    def valid_assignment_type(cls, value: str) -> str:
        if value not in ASSIGNMENT_TYPES:
            raise ValueError("invalid assignment_type")
        return value


class CrewAssignIn(BaseModel):
    staff_id: str
    position: str
    duty_role: str = "on_board"
    duty_start: str | None = None
    duty_end: str | None = None
    notes: str | None = None

    @field_validator("position")
    @classmethod
    def valid_position(cls, value: str) -> str:
        if value not in CREW_POSITIONS:
            raise ValueError("invalid crew position")
        return value

    @field_validator("duty_role")
    @classmethod
    def valid_duty_role(cls, value: str) -> str:
        if value not in CREW_DUTY_ROLES:
            raise ValueError("invalid duty_role")
        return value


class CrewUpdateIn(BaseModel):
    status: str | None = None
    check_in_at: str | None = None
    check_out_at: str | None = None
    duty_start: str | None = None
    duty_end: str | None = None
    notes: str | None = None

    @field_validator("status")
    @classmethod
    def valid_crew_status(cls, value: str | None) -> str | None:
        if value is not None and value not in CREW_STATUSES:
            raise ValueError("invalid crew status")
        return value


class CrewAvailabilityIn(BaseModel):
    staff_id: str
    start_at: str
    end_at: str
    status: str = "available"
    trip_id: str | None = None
    notes: str | None = None

    @field_validator("status")
    @classmethod
    def valid_availability_status(cls, value: str) -> str:
        if value not in AVAILABILITY_STATUSES:
            raise ValueError("invalid availability status")
        return value


class LocationIn(BaseModel):
    vehicle_id: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    timestamp: str | None = None
    received_at: str | None = None
    event_id: str | None = None
    trip_id: str | None = None
    accuracy_meters: float | None = Field(default=None, ge=0)
    speed_meters_per_second: float | None = None
    heading_degrees: float | None = None
    odometer: float | None = Field(default=None, ge=0)
    sequence: int | None = None
    source: str = "android_phone"
    device_id: str | None = None
    raw: dict[str, Any] | None = None


class BusDeviceIn(BaseModel):
    vehicle_id: str
    role: str  # onboard_computer | conductor_pda
    device_id: str | None = None
    label: str | None = None
    printer_model: str | None = None
    firmware_version: str | None = None


class DeviceHeartbeatIn(BaseModel):
    battery_percent: float | None = Field(default=None, ge=0, le=100)
    temperature_c: float | None = None
    network_type: str | None = None


class TripStartIn(BaseModel):
    vehicle_id: str
    conductor_id: str = "conductor-test"
    driver_id: str | None = None
    route_name: str | None = None
    province: str | None = None
    trip_id: str | None = None
    scheduled_trip_id: str | None = None
    occupancy_start: int = Field(default=0, ge=0)
    odometer_start: float | None = Field(default=None, ge=0)


class TripEndIn(BaseModel):
    occupancy_end: int | None = Field(default=None, ge=0)
    odometer_end: float | None = Field(default=None, ge=0)


class StopoverIn(BaseModel):
    start_time: str
    end_time: str | None = None
    duration_seconds: int | None = Field(default=None, ge=0)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    accuracy_meters: float | None = Field(default=None, ge=0)
    location_name: str | None = None
    stopover_type: str = "unknown"
    boarding: int | None = Field(default=None, ge=0)
    alighting: int | None = Field(default=None, ge=0)
    occupancy_before: int | None = Field(default=None, ge=0)
    occupancy_after: int | None = Field(default=None, ge=0)
    paying: int | None = Field(default=None, ge=0)
    free: int | None = Field(default=None, ge=0)
    rejected: int | None = Field(default=None, ge=0)
    revenue_minor: int | None = Field(default=None, ge=0)
    payment_type: str = "unknown"
    fare_type: str = "unknown"
    currency: str = "USD"
    conditional_reason: str | None = None
    note: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    source: str = "conductor"
    conductor_confirmed: bool = True
    stopover_id: str | None = None

    @field_validator("stopover_type")
    @classmethod
    def valid_type(cls, value: str) -> str:
        if value not in STOPOVER_TYPES:
            raise ValueError("invalid stopover_type")
        return value


class CorrectionIn(BaseModel):
    field_name: str
    corrected_value: Any
    reason: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    approved_by: str | None = None


class ConductorRemittanceIn(BaseModel):
    conductor_id: str
    amount_minor: int = Field(ge=0)
    trip_id: str | None = None
    shift_id: str | None = None
    payment_type: str = "cash"
    remitted_at: str | None = None
    remitted_to: str | None = None
    receipt_reference: str | None = None
    verified: bool = False
    currency: str = "USD"


class FuelIn(BaseModel):
    vehicle_id: str
    quantity: float | None = Field(default=None, ge=0)
    total_minor: int | None = Field(default=None, ge=0)
    price_per_unit_minor: int | None = Field(default=None, ge=0)
    timestamp: str | None = None
    trip_id: str | None = None
    odometer: float | None = Field(default=None, ge=0)
    vendor: str | None = None
    receipt_reference: str | None = None
    source_document: str | None = None
    payment_status: str = "unpaid"
    verified: bool = False
    currency: str = "USD"
    correction_of: str | None = None


class OdometerIn(BaseModel):
    vehicle_id: str
    odometer: float = Field(ge=0)
    timestamp: str | None = None
    trip_id: str | None = None
    engine_hours: float | None = Field(default=None, ge=0)
    source: str = "conductor"
    verified: bool = False


class ComponentIn(BaseModel):
    vehicle_id: str
    component_type: str
    component_id: str | None = None
    name: str | None = None
    position: str | None = None
    serial_number: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    installed_at: str | None = None
    installation_odometer: float | None = Field(default=None, ge=0)
    next_due_at: str | None = None
    next_due_odometer: float | None = Field(default=None, ge=0)
    next_due_engine_hours: float | None = Field(default=None, ge=0)
    service_interval_km: float | None = Field(default=None, ge=0)
    service_interval_hours: float | None = Field(default=None, ge=0)
    service_interval_days: int | None = Field(default=None, ge=0)
    expected_life_km: float | None = Field(default=None, ge=0)
    expected_life_days: int | None = Field(default=None, ge=0)
    replacement_cost_minor: int | None = Field(default=None, ge=0)
    condition_status: str = "unknown"
    inspection_required: bool = False
    safety_critical: bool = False
    priority: str = "routine"
    policy_source: str = "operator"
    policy_version: str | None = None
    warranty: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("component_type")
    @classmethod
    def valid_component(cls, value: str) -> str:
        if value not in COMPONENT_TYPES:
            raise ValueError("invalid component_type")
        return value

    @field_validator("installed_at")
    @classmethod
    def valid_installed_at(cls, value: str | None) -> str | None:
        return _validated_timestamp(value, "Installed on")

    @field_validator("next_due_at")
    @classmethod
    def valid_component_next_due_at(cls, value: str | None) -> str | None:
        return _validated_timestamp(value, "Next due on")


class ServiceIn(BaseModel):
    vehicle_id: str
    component_id: str | None = None
    service_type: str = "inspect"
    service_name: str | None = None
    performed_at: str | None = None
    odometer: float | None = Field(default=None, ge=0)
    engine_hours: float | None = Field(default=None, ge=0)
    mechanic_id: str | None = None
    vendor: str | None = None
    work_order_id: str | None = None
    condition_before: str | None = None
    condition_after: str | None = None
    measured_value: float | None = None
    parts: list[dict[str, Any]] = Field(default_factory=list)
    parts_cost_minor: int | None = Field(default=None, ge=0)
    labor_cost_minor: int | None = Field(default=None, ge=0)
    total_cost_minor: int | None = Field(default=None, ge=0)
    currency: str = "USD"
    evidence_ids: list[str] = Field(default_factory=list)
    verified: bool = False
    correction_of: str | None = None
    correction_reason: str | None = None
    next_due_at: str | None = None
    next_due_odometer: float | None = Field(default=None, ge=0)
    next_due_engine_hours: float | None = Field(default=None, ge=0)
    condition_status: str | None = None
    inspection_required: bool | None = None

    @field_validator("performed_at")
    @classmethod
    def valid_performed_at(cls, value: str | None) -> str | None:
        return _validated_timestamp(value, "Performed at")

    @field_validator("next_due_at")
    @classmethod
    def valid_service_next_due_at(cls, value: str | None) -> str | None:
        return _validated_timestamp(value, "Next due on")


class WorkOrderIn(BaseModel):
    vehicle_id: str
    title: str
    component_id: str | None = None
    service_type: str = "inspect"
    description: str | None = None
    priority: str = "routine"
    safety_critical: bool = False
    created_by: str = "mechanic-test"
    assigned_to: str | None = None
    vendor: str | None = None
    estimated_cost_minor: int | None = Field(default=None, ge=0)
    evidence_ids: list[str] = Field(default_factory=list)
    work_order_id: str | None = None


class WorkOrderTransitionIn(BaseModel):
    approved_by: str | None = None
    actual_cost_minor: int | None = Field(default=None, ge=0)
    invoice_id: str | None = None
    notes: str | None = None


class InvoiceIn(BaseModel):
    vendor: str
    invoice_number: str
    invoice_date: str
    amount_minor: int = Field(ge=0)
    total_minor: int = Field(ge=0)
    tax_minor: int = Field(default=0, ge=0)
    discount_minor: int = Field(default=0, ge=0)
    currency: str = "USD"
    vehicle_id: str | None = None
    component_id: str | None = None
    work_order_id: str | None = None
    receipt_reference: str | None = None
    source_document: str | None = None
    payment_status: str = "unpaid"
    invoice_id: str | None = None


class InvoiceVerifyIn(BaseModel):
    verified_by: str
    approved_by: str | None = None
    payment_status: str | None = None
    reconciliation_status: str | None = None


class JournalLineIn(BaseModel):
    account: str
    debit_minor: int = Field(default=0, ge=0)
    credit_minor: int = Field(default=0, ge=0)
    description: str | None = None
    vehicle_id: str | None = None
    trip_id: str | None = None
    component_id: str | None = None
    conductor_id: str | None = None
    cost_center: str | None = None
    currency: str = "USD"


class JournalIn(BaseModel):
    source_type: str
    source_id: str
    event_type: str
    lines: list[JournalLineIn]
    created_by: str
    memo: str | None = None
    occurred_at: str | None = None
    accounting_period: str | None = None
    correlation_id: str | None = None
    reversal_of: str | None = None
    source_event_id: str | None = None
    currency: str = "USD"


class ReverseJournalIn(BaseModel):
    reversal_reason: str
    created_by: str


class TripCostIn(BaseModel):
    data: dict[str, Any] = Field(default_factory=dict)


class ReportReviewIn(BaseModel):
    action: str
    reviewer: str
    corrections: list[dict[str, Any]] = Field(default_factory=list)
    note: str | None = None


class ScheduledTripIn(BaseModel):
    vehicle_id: str
    route_name: str | None = None
    scheduled_start: str
    scheduled_end: str
    capacity: int = Field(ge=1)
    fare_minor: int = Field(ge=0)
    currency: str = "USD"
    trip_id: str | None = None
    origin: str | None = None
    destination: str | None = None
    bus_type: str | None = None
    trip_code: str | None = None
    operator: str | None = None
    amenities: list[str] = Field(default_factory=list)


class ReservationIn(BaseModel):
    trip_id: str
    customer_name: str
    seat_number: int = Field(ge=1)
    customer_contact: str | None = None
    reservation_id: str | None = None
    hold_minutes: int = Field(default=10, ge=1, le=120)
    pickup: str | None = None
    dropoff: str | None = None
    passenger_count: int = Field(default=1, ge=1)


class ReservationPayIn(BaseModel):
    payment_reference: str
    idempotency_key: str | None = None
    amount_minor: int | None = Field(default=None, ge=0)
    currency: str | None = None


class TicketScanIn(BaseModel):
    credential: str
    scan_event_id: str
    trip_id: str | None = None
    scan_type: str = "check_in"
    scan_timestamp: str | None = None


class CancelReservationIn(BaseModel):
    reason: str
    refund: bool = True


class StopoverDetectIn(BaseModel):
    min_duration_seconds: int = Field(default=10, ge=1)
    stop_radius_meters: float = Field(default=30.0, ge=1)
    stop_speed_meters_per_second: float = Field(default=1.0, ge=0)
    source: str = "gps"


class ConductorWalkOnIn(BaseModel):
    paying: int = Field(default=1, ge=0)
    revenue_minor: int | None = Field(default=None, ge=0)


class OccupancyCheckpointIn(BaseModel):
    total_onboard: int = Field(ge=0)
    checkpoint_name: str = "conductor_triggered_midpoint"
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    accuracy_meters: float | None = Field(default=None, ge=0)
    evidence_ids: list[str] = Field(default_factory=list)


class WalkOnPaymentIn(BaseModel):
    paying: int = Field(default=1, ge=0)
    revenue_minor: int | None = Field(default=None, ge=0)
    currency: str = "USD"
    payment_type: str = "cash"
    fare_source: str = "conductor_passenger_agreement"
    suggested_fare_minor: int | None = Field(default=None, ge=0)
    agreed_fare_minor: int | None = Field(default=None, ge=0)
    free: int | None = Field(default=None, ge=0)
    rejected: int | None = Field(default=None, ge=0)
    receipt_reference: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    accuracy_meters: float | None = Field(default=None, ge=0)
    evidence_ids: list[str] = Field(default_factory=list)


class PrintableReceiptQrIn(BaseModel):
    ticket_id: str | None = None
    revenue_minor: int | None = Field(default=None, ge=0)
    currency: str = "USD"
    payment_type: str = "cash"
    receipt_reference: str | None = None
    expires_in_minutes: int | None = Field(default=None, ge=1, le=525600)


class VerifyReceiptQrIn(BaseModel):
    receipt_qr_id: str | None = None
    receipt_id: str | None = None
    signature: str | None = None


# ---------- Fixed vehicle device (mounted on bus, wired to ignition) ----------

class VehicleGeofenceIn(BaseModel):
    depot_latitude: float = Field(ge=-90, le=90)
    depot_longitude: float = Field(ge=-180, le=180)
    depot_radius_meters: float = Field(ge=50, le=5000)
    geofence_name: str = "depot"
    active: bool = True


class VehicleTelemetryIn(BaseModel):
    trip_id: str | None = None
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_meters: float | None = Field(default=None, ge=0)
    speed_meters_per_second: float | None = Field(default=None, ge=0)
    heading_degrees: float | None = None
    odometer: float | None = Field(default=None, ge=0)
    engine_on: bool = False
    timestamp: str | None = None
    event_id: str | None = None
    source: str = "fixed_device"
    device_id: str | None = None
    raw: dict[str, Any] | None = None


# ---------- APC / CCTV third-party sensor counts ----------

class ApcCountIn(BaseModel):
    vehicle_id: str
    stopover_id: str | None = None
    stop_sequence: int | None = Field(default=None, ge=1)
    stop_latitude: float | None = Field(default=None, ge=-90, le=90)
    stop_longitude: float | None = Field(default=None, ge=-180, le=180)
    boarding_count: int = Field(default=0, ge=0)
    alighting_count: int = Field(default=0, ge=0)
    timestamp: str | None = None
    source: str = "apc_sensor"
    sensor_id: str | None = None
    camera_id: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    evidence_ids: list[str] = Field(default_factory=list)


# ---------- Cash handover: conductor -> admin ----------

class CashHandoverIn(BaseModel):
    conductor_id: str | None = None
    admin_id: str | None = None
    amount_minor: int = Field(ge=0)
    currency: str = "USD"
    collected_by_conductor_minor: int = Field(ge=0)
    agreed_by_admin_minor: int | None = Field(default=None, ge=0)
    handover_timestamp: str | None = None
    receipt_reference: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    shortage_minor: int | None = Field(default=None, ge=0)
    overage_minor: int | None = Field(default=None, ge=0)
    notes: str | None = None


# ---------- Admin trip closing ----------

class TripCloseIn(BaseModel):
    admin_id: str | None = None
    closing_reason: str = Field(min_length=1)
    final_revenue_minor: int | None = Field(default=None, ge=0)
    final_occupancy_end: int | None = Field(default=None, ge=0)
    evidence_ids: list[str] = Field(default_factory=list)
    approval_notes: str | None = None


# ---------- Daily submission to accounting ----------

class DailySubmissionIn(BaseModel):
    admin_id: str | None = None
    submission_date: str
    total_cash_minor: int = Field(ge=0)
    total_trips: int = Field(ge=0)
    total_variance_minor: int | None = Field(default=None)
    evidence_ids: list[str] = Field(default_factory=list)
    accounting_period: str | None = None
    notes: str | None = None


# ---------- Offline event sync ----------

class OfflineEventIn(BaseModel):
    event_type: str
    payload: dict[str, Any]
    occurred_at: str | None = None
    source: str = "offline_queue"
    vehicle_id: str | None = None
    trip_id: str | None = None
    device_id: str | None = None


# ---------- Stopover type input (popup when bus stops 5+ min) ----------

class StopoverTypeIn(BaseModel):
    stopover_id: str | None = None
    stopover_type: str
    note: str | None = None


# ---------- Simplified checkpoint: conductor enters total_onboard only ----------

class CheckpointInputIn(BaseModel):
    total_onboard: int = Field(ge=0)


# ---------- Issue anonymous onboarding ticket (walk-on passenger) ----------

class IssueOnboardingTicketIn(BaseModel):
    ticket_id: str | None = None
    boarding_location_name: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    accuracy_meters: float | None = Field(default=None, ge=0)
    expires_in_minutes: int | None = Field(default=None, ge=1, le=525600)


# ---------- NVR + camera registry ----------

class NvrIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    vehicle_id: str | None = None
    make: str | None = Field(default=None, max_length=80)
    model: str | None = Field(default=None, max_length=80)
    serial_number: str | None = Field(default=None, max_length=80)
    ip_address: str | None = Field(default=None, max_length=80)
    port: int | None = Field(default=None, ge=0, le=65535)
    rtsp_port: int | None = Field(default=None, ge=0, le=65535)
    onvif_port: int | None = Field(default=None, ge=0, le=65535)
    storage_path: str | None = Field(default=None, max_length=200)
    retention_days: int | None = Field(default=None, ge=0)
    storage_total_gb: float | None = Field(default=None, ge=0)
    storage_used_gb: float | None = Field(default=None, ge=0)
    status: str = "online"
    firmware_version: str | None = Field(default=None, max_length=60)

    @field_validator("status")
    @classmethod
    def valid_status(cls, value: str) -> str:
        if value not in NVR_STATUSES:
            raise ValueError("invalid NVR status")
        return value


class NvrStatusIn(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def valid_status(cls, value: str) -> str:
        if value not in NVR_STATUSES:
            raise ValueError("invalid NVR status")
        return value


class CameraIn(BaseModel):
    nvr_id: str | None = None
    vehicle_id: str
    name: str = Field(min_length=1, max_length=120)
    position: str
    direction: str = "both"
    rtsp_url: str | None = Field(default=None, max_length=200)
    stream_type: str | None = None
    resolution: str | None = Field(default=None, max_length=40)
    fps: float | None = Field(default=None, ge=0)
    analytics_enabled: bool = False
    confidence_threshold: float | None = Field(default=None, ge=0, le=1)
    status: str = "active"

    @field_validator("position")
    @classmethod
    def valid_position(cls, value: str) -> str:
        if value not in CAMERA_POSITIONS:
            raise ValueError("invalid camera position")
        return value

    @field_validator("direction")
    @classmethod
    def valid_direction(cls, value: str) -> str:
        if value not in CAMERA_DIRECTIONS:
            raise ValueError("invalid camera direction")
        return value

    @field_validator("stream_type")
    @classmethod
    def valid_stream_type(cls, value: str | None) -> str | None:
        if value is not None and value not in CAMERA_STREAM_TYPES:
            raise ValueError("invalid stream_type")
        return value

    @field_validator("status")
    @classmethod
    def valid_status(cls, value: str) -> str:
        if value not in CAMERA_STATUSES:
            raise ValueError("invalid camera status")
        return value


class CameraStatusIn(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def valid_status(cls, value: str) -> str:
        if value not in CAMERA_STATUSES:
            raise ValueError("invalid camera status")
        return value


class CctvHeadcountIn(BaseModel):
    camera_id: str
    vehicle_id: str
    stopover_id: str | None = None
    stop_sequence: int | None = Field(default=None, ge=1)
    stop_latitude: float | None = Field(default=None, ge=-90, le=90)
    stop_longitude: float | None = Field(default=None, ge=-180, le=180)
    boarding_count: int = Field(default=0, ge=0)
    alighting_count: int = Field(default=0, ge=0)
    timestamp: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    evidence_ids: list[str] = Field(default_factory=list)


# ---------- Signed immutable report snapshots ----------

class ReportSnapshotIn(BaseModel):
    version: int | None = None
    signing_key_id: str | None = None


class ReportSnapshotVerifyIn(BaseModel):
    pass


# ---------- Maintenance plan + reminders ----------

class MaintenancePlanIn(BaseModel):
    bus_type: str
    manufacturer: str | None = Field(default=None, max_length=80)
    model: str | None = Field(default=None, max_length=80)
    year: int | None = Field(default=None, ge=1900)
    current_odometer_km: float | None = Field(default=None, ge=0)
    current_engine_hours: float | None = Field(default=None, ge=0)
    last_service_at: str | None = None
    last_service_odometer_km: float | None = Field(default=None, ge=0)
    last_service_engine_hours: float | None = Field(default=None, ge=0)
    oil_change_interval_km: float | None = Field(default=None, ge=0)
    oil_change_interval_hours: float | None = Field(default=None, ge=0)
    oil_change_interval_days: int | None = Field(default=None, ge=0)
    service_interval_km: float | None = Field(default=None, ge=0)
    service_interval_days: int | None = Field(default=None, ge=0)
    tire_rotation_interval_km: float | None = Field(default=None, ge=0)
    brake_inspection_interval_km: float | None = Field(default=None, ge=0)
    notes: str | None = None

    @field_validator("bus_type")
    @classmethod
    def valid_bus_type(cls, value: str) -> str:
        if value not in BUS_TYPES:
            raise ValueError("invalid bus_type")
        return value


class MaintenancePlanUpdateIn(BaseModel):
    current_odometer_km: float | None = Field(default=None, ge=0)
    current_engine_hours: float | None = Field(default=None, ge=0)
    last_service_at: str | None = None
    last_service_odometer_km: float | None = Field(default=None, ge=0)
    last_service_engine_hours: float | None = Field(default=None, ge=0)
    notes: str | None = None


class ServiceReminderIn(BaseModel):
    plan_id: str | None = None
    reminder_type: str
    description: str = Field(min_length=1, max_length=200)
    due_odometer_km: float | None = Field(default=None, ge=0)
    due_date: str | None = None
    current_odometer_km_at_creation: float | None = Field(default=None, ge=0)
    notes: str | None = None

    @field_validator("reminder_type")
    @classmethod
    def valid_reminder_type(cls, value: str) -> str:
        if value not in REMINDER_TYPES:
            raise ValueError("invalid reminder_type")
        return value


class ServiceReminderUpdateIn(BaseModel):
    status: str | None = None
    acknowledged_by: str | None = Field(default=None, max_length=120)
    completed_by: str | None = Field(default=None, max_length=120)
    notes: str | None = None

    @field_validator("status")
    @classmethod
    def valid_status(cls, value: str | None) -> str | None:
        if value is not None and value not in REMINDER_STATUSES:
            raise ValueError("invalid status")
        return value


class MaintenanceScheduleReportIn(BaseModel):
    plan_id: str
    currency: str = "PHP"


class ExecutiveAskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
