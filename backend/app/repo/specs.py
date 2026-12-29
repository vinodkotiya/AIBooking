"""Container definitions shared by init script, Fake_Container factory and Bicep consistency test."""
from dataclasses import dataclass

PARTITION_KEY_PATH = "/tenant_id"


@dataclass(frozen=True)
class ContainerSpec:
    name: str
    partition_key_path: str = PARTITION_KEY_PATH
    unique_keys: tuple[tuple[str, ...], ...] = ()


CONTAINER_SPECS: dict[str, ContainerSpec] = {
    "tenants": ContainerSpec("tenants", unique_keys=(("/tenant_slug",),)),
    "users": ContainerSpec("users", unique_keys=(("/oid",), ("/email",))),
    "services": ContainerSpec("services"),
    "bookings": ContainerSpec("bookings"),
    "availability": ContainerSpec("availability"),
    "slot_claims": ContainerSpec("slot_claims"),
    "registry": ContainerSpec("registry"),
}
