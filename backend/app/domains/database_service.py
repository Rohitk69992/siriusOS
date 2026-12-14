from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import math
from typing import Any
import uuid

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import DomainConflictError, DomainValidationError, EntityNotFoundError
from app.domains.relationships import ensure_target_exists_and_active
from app.domains.shared import (
    check_version_precondition,
    ensure_version_bumped,
    map_integrity_error,
    parse_date_only,
    record_activity,
    register_workspace_entity,
    validate_safe_url,
    verify_registry_entity,
)
from app.models.databases import (
    CustomDatabase,
    CustomDatabaseProperty,
    CustomDatabaseRecord,
    CustomDatabaseRecordValue,
    CustomDatabaseView,
)
from app.schemas.learning_databases import (
    CustomDatabaseCreate,
    CustomDatabaseRead,
    CustomDatabaseSummaryRead,
    CustomDatabaseUpdate,
    DatabasePropertyInput,
    DatabasePropertyRead,
    DatabasePropertyReorderRequest,
    DatabasePropertyUpdate,
    DatabaseRecordCreate,
    DatabaseRecordRead,
    DatabaseRecordUpdate,
    DatabaseViewInput,
    DatabaseViewRead,
    DatabaseViewUpdate,
)

RELATION_TARGET_TO_ENTITY: dict[str, str] = {
    "resources": "resource",
    "notes": "note",
    "tasks": "task",
    "projects": "project",
}
ALLOWED_RELATION_ENTITY_TYPES: frozenset[str] = frozenset({"resource", "note", "task", "project"})
OPTION_BASED_TYPES: frozenset[str] = frozenset({"select", "status", "multi_select"})


def _normalize_options(prop_type: str, raw_options: list[str] | None) -> list[str] | None:
    if prop_type not in OPTION_BASED_TYPES:
        return None
    if raw_options is None:
        return None
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw_options:
        s = item.strip()
        if s and s not in seen:
            seen.add(s)
            cleaned.append(s)
    return cleaned


def _normalize_relation_target(prop_type: str, relation_target: str | None) -> str | None:
    if prop_type != "relation":
        if relation_target is not None:
            raise DomainValidationError("relationTarget is only allowed when property type is 'relation'.")
        return None
    if relation_target is not None and relation_target not in RELATION_TARGET_TO_ENTITY:
        raise DomainValidationError("relationTarget must be one of: resources, notes, tasks, projects.")
    return relation_target


def _extract_cell_value(cell: CustomDatabaseRecordValue, prop: CustomDatabaseProperty) -> Any:
    ptype = prop.property_type
    if ptype in {"text", "long_text", "select", "status", "url"}:
        return cell.value_text
    if ptype == "number":
        if cell.value_number is None:
            return None
        if cell.value_number == cell.value_number.to_integral_value():
            return int(cell.value_number)
        return float(cell.value_number)
    if ptype == "date":
        return cell.value_date.isoformat() if cell.value_date else None
    if ptype == "checkbox":
        return cell.value_boolean
    if ptype == "multi_select":
        return cell.value_json
    if ptype == "relation":
        return str(cell.value_relation_entity_id) if cell.value_relation_entity_id else None
    if ptype == "file":
        return str(cell.value_attachment_id) if cell.value_attachment_id else None
    return None


def _build_cell_slots(
    db: Session,
    *,
    prop_type: str,
    options: list[str] | None,
    relation_target: str | None,
    raw_val: Any,
    prop_label: str,
) -> dict[str, Any] | None:
    """
    Validate and coerce a raw API cell value into a single typed SQL column dict.
    None deletes a cell. An empty slot map records an explicit null.
    """
    if raw_val is None:
        return {}

    if prop_type in {"text", "long_text"}:
        if not isinstance(raw_val, str):
            raise DomainValidationError(f"Property '{prop_label}' requires a string value.")
        return {"value_text": raw_val[:50_000]}

    if prop_type in {"select", "status"}:
        if not isinstance(raw_val, str):
            raise DomainValidationError(f"Property '{prop_label}' requires a string option value.")
        trimmed = raw_val.strip()
        if not trimmed:
            return None
        if options is not None and trimmed not in options:
            raise DomainValidationError(
                f"Invalid option '{trimmed}' for property '{prop_label}'. Allowed options: {', '.join(options)}."
            )
        return {"value_text": trimmed}

    if prop_type == "multi_select":
        if not isinstance(raw_val, list) or not all(isinstance(x, str) for x in raw_val):
            raise DomainValidationError(f"Property '{prop_label}' requires a list of option strings.")
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in raw_val:
            s = item.strip()
            if s and s not in seen:
                if options is not None and s not in options:
                    raise DomainValidationError(
                        f"Invalid option '{s}' for property '{prop_label}'. Allowed options: {', '.join(options)}."
                    )
                seen.add(s)
                cleaned.append(s)
        return {"value_json": cleaned}

    if prop_type == "number":
        if isinstance(raw_val, bool):
            raise DomainValidationError(f"Property '{prop_label}' requires a numeric value, not boolean.")
        if isinstance(raw_val, str):
            s = raw_val.strip()
            if not s:
                return None
            try:
                dec = Decimal(s)
            except InvalidOperation as exc:
                raise DomainValidationError(f"Property '{prop_label}' requires a valid number.") from exc
        elif isinstance(raw_val, (int, float, Decimal)):
            if isinstance(raw_val, float) and not math.isfinite(raw_val):
                raise DomainValidationError(f"Property '{prop_label}' number must be finite.")
            dec = Decimal(str(raw_val))
        else:
            raise DomainValidationError(f"Property '{prop_label}' requires a valid number.")
        return {"value_number": dec}

    if prop_type == "date":
        if not isinstance(raw_val, str):
            raise DomainValidationError(f"Property '{prop_label}' requires a YYYY-MM-DD date string.")
        if not raw_val.strip():
            return None
        d = parse_date_only(raw_val)
        return {"value_date": d}

    if prop_type == "checkbox":
        if not isinstance(raw_val, bool):
            raise DomainValidationError(f"Property '{prop_label}' requires a boolean value.")
        return {"value_boolean": raw_val}

    if prop_type == "url":
        if not isinstance(raw_val, str):
            raise DomainValidationError(f"Property '{prop_label}' requires a URL string.")
        if not raw_val.strip():
            return None
        res = validate_safe_url(raw_val)
        if not res.valid or not res.url:
            raise DomainValidationError(res.error or f"Invalid URL for property '{prop_label}'.")
        return {"value_text": res.url}

    if prop_type == "relation":
        target_id: uuid.UUID
        target_type: str | None = None
        if isinstance(raw_val, dict):
            raw_id = raw_val.get("id")
            raw_type = raw_val.get("type")
            if not raw_id:
                return None
            try:
                target_id = uuid.UUID(str(raw_id))
            except ValueError as exc:
                raise DomainValidationError(f"Invalid UUID for relation property '{prop_label}'.") from exc
            if raw_type is not None:
                target_type = str(raw_type)
        elif isinstance(raw_val, str):
            s = raw_val.strip()
            if not s:
                return None
            try:
                target_id = uuid.UUID(s)
            except ValueError as exc:
                raise DomainValidationError(f"Invalid UUID for relation property '{prop_label}'.") from exc
        else:
            raise DomainValidationError(f"Property '{prop_label}' requires a valid target entity UUID.")

        expected_type = RELATION_TARGET_TO_ENTITY.get(relation_target) if relation_target else None
        if expected_type is not None:
            if target_type is not None and target_type != expected_type:
                raise DomainValidationError(
                    f"Property '{prop_label}' requires entities of type '{expected_type}'."
                )
            ensure_target_exists_and_active(db, entity_id=target_id, expected_type=expected_type)
            resolved_type = expected_type
        else:
            reg = verify_registry_entity(db, entity_id=target_id)
            if reg.entity_type not in ALLOWED_RELATION_ENTITY_TYPES:
                raise DomainValidationError(
                    f"Relation entity type '{reg.entity_type}' cannot be linked in custom databases."
                )
            if target_type is not None and target_type != reg.entity_type:
                raise DomainValidationError("Relation target entity type mismatch.")
            ensure_target_exists_and_active(db, entity_id=target_id, expected_type=reg.entity_type)
            resolved_type = reg.entity_type

        return {
            "value_relation_entity_type": resolved_type,
            "value_relation_entity_id": target_id,
        }

    if prop_type == "file":
        if isinstance(raw_val, str) and not raw_val.strip():
            return None
        try:
            att_id = uuid.UUID(str(raw_val))
        except ValueError as exc:
            raise DomainValidationError(f"Property '{prop_label}' requires a valid attachment UUID.") from exc
        ensure_target_exists_and_active(db, entity_id=att_id, expected_type="attachment")
        return {"value_attachment_id": att_id}

    raise DomainValidationError(f"Unsupported property type {prop_type!r}.")


def _to_prop_read(p: CustomDatabaseProperty) -> DatabasePropertyRead:
    return DatabasePropertyRead(
        id=p.property_key,
        name=p.name,
        type=p.property_type,  # type: ignore[arg-type]
        options=p.options_json,
        relation_target=p.relation_target,  # type: ignore[arg-type]
        width=p.width_px,
        sort_order=p.sort_order,
    )


def _to_view_read(v: CustomDatabaseView) -> DatabaseViewRead:
    return DatabaseViewRead(
        id=v.view_key,
        name=v.name,
        type=v.view_type,  # type: ignore[arg-type]
        group_by_property_id=v.group_by_property_key,
        sort_by_property_id=v.sort_by_property_key,
        sort_dir=v.sort_dir,  # type: ignore[arg-type]
        filter_text=v.filter_text,
        sort_order=v.sort_order,
    )


def _hydrate_records(
    db: Session,
    *,
    database_id: uuid.UUID,
    props: list[CustomDatabaseProperty],
    records: list[CustomDatabaseRecord],
) -> list[DatabaseRecordRead]:
    if not records:
        return []
    prop_by_id = {p.id: p for p in props}
    rec_ids = [r.id for r in records]
    present = {r.id: set() for r in records}
    empty_text = {r.id: [] for r in records}
    cells_by_rec: dict[uuid.UUID, dict[str, Any]] = {
        r.id: {p.property_key: None for p in props} for r in records
    }
    for cell in db.scalars(
        select(CustomDatabaseRecordValue).where(
            CustomDatabaseRecordValue.database_id == database_id,
            CustomDatabaseRecordValue.record_id.in_(rec_ids),
        )
    ).all():
        p = prop_by_id.get(cell.property_id)
        if p is not None:
            present[cell.record_id].add(p.property_key)
            value = _extract_cell_value(cell, p)
            # Preserve v1's dense null projection. New clients recover exact text and presence.
            if value == "" and p.property_type in {"text", "long_text"}:
                empty_text[cell.record_id].append(p.property_key)
                value = None
            cells_by_rec[cell.record_id][p.property_key] = value

    return [
        DatabaseRecordRead(
            id=r.id,
            values=cells_by_rec[r.id],
            missing_keys=[p.property_key for p in props if p.property_key not in present[r.id]],
            empty_text_keys=sorted(empty_text[r.id]),
            sort_order=r.sort_order,
            version=r.version,
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in records
    ]


def _hydrate_database_detail(db: Session, row: CustomDatabase) -> CustomDatabaseRead:
    props = list(
        db.scalars(
            select(CustomDatabaseProperty)
            .where(CustomDatabaseProperty.database_id == row.id)
            .order_by(CustomDatabaseProperty.sort_order.asc(), CustomDatabaseProperty.id.asc())
        ).all()
    )
    views = list(
        db.scalars(
            select(CustomDatabaseView)
            .where(CustomDatabaseView.database_id == row.id)
            .order_by(CustomDatabaseView.sort_order.asc(), CustomDatabaseView.id.asc())
        ).all()
    )
    records = list(
        db.scalars(
            select(CustomDatabaseRecord)
            .where(CustomDatabaseRecord.database_id == row.id)
            .order_by(CustomDatabaseRecord.sort_order.asc(), CustomDatabaseRecord.created_at.desc())
        ).all()
    )
    hydrated_recs = _hydrate_records(db, database_id=row.id, props=props, records=records)
    return CustomDatabaseRead(
        id=row.id,
        name=row.name,
        description=row.description,
        icon=row.icon,
        favorite=row.favorite,
        properties=[_to_prop_read(p) for p in props],
        records=hydrated_recs,
        views=[_to_view_read(v) for v in views],
        record_count=len(hydrated_recs),
        version=row.version,
        archived_at=row.archived_at,
        deleted_at=row.deleted_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _validate_view_property_keys(
    *,
    prop_keys: set[str],
    group_by: str | None,
    sort_by: str | None,
) -> None:
    if group_by is not None and group_by not in prop_keys:
        raise DomainValidationError(f"groupByPropertyId '{group_by}' does not exist in database schema.")
    if sort_by is not None and sort_by not in prop_keys:
        raise DomainValidationError(f"sortByPropertyId '{sort_by}' does not exist in database schema.")


def list_databases(
    db: Session,
    *,
    search: str | None = None,
    favorite: bool | None = None,
    include_archived: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[CustomDatabaseSummaryRead], int]:
    stmt = select(CustomDatabase).where(CustomDatabase.deleted_at.is_(None))
    if not include_archived:
        stmt = stmt.where(CustomDatabase.archived_at.is_(None))
    if favorite is not None:
        stmt = stmt.where(CustomDatabase.favorite.is_(favorite))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(or_(CustomDatabase.name.ilike(pat), CustomDatabase.description.ilike(pat)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(CustomDatabase.updated_at.desc(), CustomDatabase.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    if not rows:
        return [], int(total)

    ids = [r.id for r in rows]
    props_map: dict[uuid.UUID, list[DatabasePropertyRead]] = {did: [] for did in ids}
    for p in db.scalars(
        select(CustomDatabaseProperty)
        .where(CustomDatabaseProperty.database_id.in_(ids))
        .order_by(CustomDatabaseProperty.database_id, CustomDatabaseProperty.sort_order.asc())
    ).all():
        props_map[p.database_id].append(_to_prop_read(p))

    views_map: dict[uuid.UUID, list[DatabaseViewRead]] = {did: [] for did in ids}
    for v in db.scalars(
        select(CustomDatabaseView)
        .where(CustomDatabaseView.database_id.in_(ids))
        .order_by(CustomDatabaseView.database_id, CustomDatabaseView.sort_order.asc())
    ).all():
        views_map[v.database_id].append(_to_view_read(v))

    counts_map: dict[uuid.UUID, int] = {did: 0 for did in ids}
    for did, cnt in db.execute(
        select(CustomDatabaseRecord.database_id, func.count())
        .where(CustomDatabaseRecord.database_id.in_(ids))
        .group_by(CustomDatabaseRecord.database_id)
    ).all():
        counts_map[did] = int(cnt)

    out = [
        CustomDatabaseSummaryRead(
            id=d.id,
            name=d.name,
            description=d.description,
            icon=d.icon,
            favorite=d.favorite,
            properties=props_map.get(d.id, []),
            views=views_map.get(d.id, []),
            record_count=counts_map.get(d.id, 0),
            version=d.version,
            archived_at=d.archived_at,
            deleted_at=d.deleted_at,
            created_at=d.created_at,
            updated_at=d.updated_at,
        )
        for d in rows
    ]
    return out, int(total)


def create_database(db: Session, payload: CustomDatabaseCreate) -> CustomDatabaseRead:
    clean_name = payload.name.strip()
    if not clean_name:
        raise DomainValidationError("Custom database name cannot be empty.")

    db_id = register_workspace_entity(db, entity_type="database")
    row = CustomDatabase(
        id=db_id,
        entity_type="database",
        name=clean_name,
        description=payload.description,
        icon=payload.icon.strip() or "Table2",
        favorite=payload.favorite,
    )
    db.add(row)
    db.flush()

    prop_rows: dict[str, CustomDatabaseProperty] = {}
    for idx, p_in in enumerate(payload.properties):
        pkey = (p_in.id or f"col-{uuid.uuid4().hex[:8]}").strip()
        if not pkey:
            raise DomainValidationError("Property key cannot be empty.")
        if pkey in prop_rows:
            raise DomainConflictError(f"Duplicate property key '{pkey}'.")
        clean_pname = p_in.name.strip()
        if not clean_pname:
            raise DomainValidationError("Property name cannot be empty.")
        rel_target = _normalize_relation_target(p_in.type, p_in.relation_target)
        opts = _normalize_options(p_in.type, p_in.options)
        prop_obj = CustomDatabaseProperty(
            database_id=db_id,
            property_key=pkey,
            name=clean_pname,
            property_type=p_in.type,
            options_json=opts,
            relation_target=rel_target,
            width_px=p_in.width,
            sort_order=p_in.sort_order if p_in.sort_order is not None else idx,
        )
        db.add(prop_obj)
        prop_rows[pkey] = prop_obj

    db.flush()

    prop_keys = set(prop_rows.keys())
    view_keys_seen: set[str] = set()
    views_to_add = list(payload.views)
    if not views_to_add:
        views_to_add = [DatabaseViewInput(id="v-default", name="Table", type="table", sort_order=0)]
    for v_idx, v_in in enumerate(views_to_add):
        vkey = (v_in.id or f"v-{uuid.uuid4().hex[:8]}").strip()
        if vkey in view_keys_seen:
            raise DomainConflictError(f"Duplicate view key '{vkey}'.")
        view_keys_seen.add(vkey)
        _validate_view_property_keys(
            prop_keys=prop_keys,
            group_by=v_in.group_by_property_id,
            sort_by=v_in.sort_by_property_id,
        )
        db.add(
            CustomDatabaseView(
                database_id=db_id,
                view_key=vkey,
                name=v_in.name.strip(),
                view_type=v_in.type,
                group_by_property_key=v_in.group_by_property_id,
                sort_by_property_key=v_in.sort_by_property_id,
                sort_dir=v_in.sort_dir,
                filter_text=v_in.filter_text,
                sort_order=v_in.sort_order if v_in.sort_order is not None else v_idx,
            )
        )

    for r_idx, rec_in in enumerate(payload.records):
        rec_obj = CustomDatabaseRecord(
            id=rec_in.id or uuid.uuid4(),
            database_id=db_id,
            sort_order=rec_in.sort_order if rec_in.sort_order is not None else r_idx,
        )
        db.add(rec_obj)
        db.flush()
        for pk, raw_val in rec_in.values.items():
            prop_obj = prop_rows.get(pk)
            if prop_obj is None:
                raise DomainValidationError(f"Unknown property key '{pk}' in record values.")
            slots = _build_cell_slots(
                db,
                prop_type=prop_obj.property_type,
                options=prop_obj.options_json,
                relation_target=prop_obj.relation_target,
                raw_val=raw_val,
                prop_label=prop_obj.name,
            )
            if slots is not None:
                db.add(
                    CustomDatabaseRecordValue(
                        database_id=db_id,
                        record_id=rec_obj.id,
                        property_id=prop_obj.id,
                        **slots,
                    )
                )

    try:
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc

    record_activity(
        db,
        action="Created custom database",
        entity_type="database",
        entity_id=db_id,
        entity_title=clean_name,
    )
    db.flush()
    db.refresh(row)
    return _hydrate_database_detail(db, row)


def get_database(db: Session, database_id: uuid.UUID) -> CustomDatabaseRead:
    row = db.scalar(
        select(CustomDatabase).where(CustomDatabase.id == database_id, CustomDatabase.deleted_at.is_(None))
    )
    if row is None:
        raise EntityNotFoundError("Custom database not found.")
    return _hydrate_database_detail(db, row)


def _apply_property_schema_change(
    db: Session,
    *,
    database_id: uuid.UUID,
    prop: CustomDatabaseProperty,
    new_type: str,
    new_options: list[str] | None,
    new_relation_target: str | None,
    conversion_policy: str,
) -> None:
    schema_changed = (
        new_type != prop.property_type
        or new_relation_target != prop.relation_target
        or (new_options is not None and new_options != prop.options_json)
    )
    if not schema_changed:
        return

    existing_cells = list(
        db.scalars(
            select(CustomDatabaseRecordValue)
            .where(
                CustomDatabaseRecordValue.database_id == database_id,
                CustomDatabaseRecordValue.property_id == prop.id,
            )
            .with_for_update()
        ).all()
    )
    if not existing_cells:
        prop.property_type = new_type
        prop.options_json = new_options
        prop.relation_target = new_relation_target
        db.flush()
        return

    converted_rows: list[tuple[uuid.UUID, dict[str, Any]]] = []
    conflicts: list[str] = []

    for cell in existing_cells:
        old_val = _extract_cell_value(cell, prop)
        if old_val is None:
            converted_rows.append((cell.record_id, {}))
            continue
        coerced_input = old_val
        if prop.property_type in {"number", "checkbox", "date"} and new_type in {"text", "long_text"}:
            coerced_input = str(old_val)
        elif prop.property_type == "url" and new_type in {"text", "long_text"}:
            coerced_input = str(old_val)
        try:
            slots = _build_cell_slots(
                db,
                prop_type=new_type,
                options=new_options,
                relation_target=new_relation_target,
                raw_val=coerced_input,
                prop_label=prop.name,
            )
            if slots is not None:
                converted_rows.append((cell.record_id, slots))
        except DomainValidationError:
            conflicts.append(str(cell.record_id))

    if conflicts and conversion_policy == "strict":
        raise DomainConflictError(
            f"Schema change on property '{prop.name}' would invalidate {len(conflicts)} existing cell(s). "
            "Pass conversionPolicy='clear_incompatible' to clear incompatible values."
        )

    db.execute(
        delete(CustomDatabaseRecordValue).where(
            CustomDatabaseRecordValue.database_id == database_id,
            CustomDatabaseRecordValue.property_id == prop.id,
        )
    )
    db.flush()
    prop.property_type = new_type
    prop.options_json = new_options
    prop.relation_target = new_relation_target
    db.flush()

    for rec_id, slots in converted_rows:
        db.add(
            CustomDatabaseRecordValue(
                database_id=database_id,
                record_id=rec_id,
                property_id=prop.id,
                **slots,
            )
        )
    db.flush()


def _sync_database_properties(
    db: Session,
    *,
    database_id: uuid.UUID,
    props_in: list[DatabasePropertyInput],
    conversion_policy: str,
) -> set[str]:
    existing_by_key = {
        p.property_key: p
        for p in db.scalars(
            select(CustomDatabaseProperty)
            .where(CustomDatabaseProperty.database_id == database_id)
            .with_for_update()
        ).all()
    }
    kept_keys: set[str] = set()
    for idx, p_in in enumerate(props_in):
        pkey = (p_in.id or f"col-{uuid.uuid4().hex[:8]}").strip()
        if not pkey:
            raise DomainValidationError("Property key cannot be empty.")
        if pkey in kept_keys:
            raise DomainConflictError(f"Duplicate property key '{pkey}'.")
        kept_keys.add(pkey)
        clean_name = p_in.name.strip()
        if not clean_name:
            raise DomainValidationError("Property name cannot be empty.")
        rel_target = _normalize_relation_target(p_in.type, p_in.relation_target)
        opts = _normalize_options(p_in.type, p_in.options)
        sort_ord = p_in.sort_order if p_in.sort_order is not None else idx

        if pkey in existing_by_key:
            prop = existing_by_key[pkey]
            prop.name = clean_name
            prop.width_px = p_in.width
            prop.sort_order = sort_ord
            _apply_property_schema_change(
                db,
                database_id=database_id,
                prop=prop,
                new_type=p_in.type,
                new_options=opts,
                new_relation_target=rel_target,
                conversion_policy=conversion_policy,
            )
        else:
            db.add(
                CustomDatabaseProperty(
                    database_id=database_id,
                    property_key=pkey,
                    name=clean_name,
                    property_type=p_in.type,
                    options_json=opts,
                    relation_target=rel_target,
                    width_px=p_in.width,
                    sort_order=sort_ord,
                )
            )
    db.flush()

    removed = [p for k, p in existing_by_key.items() if k not in kept_keys]
    if removed:
        removed_keys = [p.property_key for p in removed]
        for v in db.scalars(
            select(CustomDatabaseView).where(CustomDatabaseView.database_id == database_id).with_for_update()
        ).all():
            if v.group_by_property_key in removed_keys:
                v.group_by_property_key = None
            if v.sort_by_property_key in removed_keys:
                v.sort_by_property_key = None
        for p in removed:
            db.delete(p)
        db.flush()

    return kept_keys


def update_database(
    db: Session,
    database_id: uuid.UUID,
    payload: CustomDatabaseUpdate,
    *,
    if_match_version: int | None = None,
) -> CustomDatabaseRead:
    row = db.scalar(
        select(CustomDatabase)
        .where(CustomDatabase.id == database_id, CustomDatabase.deleted_at.is_(None))
        .with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Custom database not found.")
    check_version_precondition(
        current_version=row.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = row.version

    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        clean_name = payload.name.strip()
        if not clean_name:
            raise DomainValidationError("Custom database name cannot be empty.")
        row.name = clean_name
    if "description" in fields and payload.description is not None:
        row.description = payload.description
    if "icon" in fields and payload.icon is not None:
        row.icon = payload.icon.strip() or "Table2"
    if "favorite" in fields and payload.favorite is not None:
        row.favorite = payload.favorite
    if "archived_at" in fields:
        row.archived_at = payload.archived_at

    if "properties" in fields and payload.properties is not None:
        prop_keys = _sync_database_properties(
            db,
            database_id=row.id,
            props_in=payload.properties,
            conversion_policy=payload.conversion_policy,
        )
    else:
        prop_keys = set(
            db.scalars(
                select(CustomDatabaseProperty.property_key).where(CustomDatabaseProperty.database_id == row.id)
            ).all()
        )

    if "views" in fields and payload.views is not None:
        seen_vkeys: set[str] = set()
        db.execute(delete(CustomDatabaseView).where(CustomDatabaseView.database_id == row.id))
        for idx, v_in in enumerate(payload.views):
            vkey = (v_in.id or f"v-{uuid.uuid4().hex[:8]}").strip()
            if vkey in seen_vkeys:
                raise DomainConflictError(f"Duplicate view key '{vkey}'.")
            seen_vkeys.add(vkey)
            _validate_view_property_keys(
                prop_keys=prop_keys,
                group_by=v_in.group_by_property_id,
                sort_by=v_in.sort_by_property_id,
            )
            db.add(
                CustomDatabaseView(
                    database_id=row.id,
                    view_key=vkey,
                    name=v_in.name.strip(),
                    view_type=v_in.type,
                    group_by_property_key=v_in.group_by_property_id,
                    sort_by_property_key=v_in.sort_by_property_id,
                    sort_dir=v_in.sort_dir,
                    filter_text=v_in.filter_text,
                    sort_order=v_in.sort_order if v_in.sort_order is not None else idx,
                )
            )

    try:
        ensure_version_bumped(db, row, baseline_version=baseline_version)
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc

    return _hydrate_database_detail(db, row)


def soft_delete_database(
    db: Session,
    database_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> CustomDatabaseRead:
    row = db.scalar(
        select(CustomDatabase)
        .where(CustomDatabase.id == database_id, CustomDatabase.deleted_at.is_(None))
        .with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Custom database not found.")
    check_version_precondition(
        current_version=row.version,
        if_match_version=if_match_version,
    )
    row.deleted_at = datetime.now(timezone.utc)
    record_activity(
        db,
        action="Moved custom database to Trash",
        entity_type="database",
        entity_id=row.id,
        entity_title=row.name,
    )
    db.flush()
    db.refresh(row)
    return _hydrate_database_detail(db, row)


# ---------------------------------------------------------------------------
# Properties, Views, Records & Single-Cell Operations (under parent lock)
# ---------------------------------------------------------------------------
def _lock_active_database(db: Session, database_id: uuid.UUID) -> CustomDatabase:
    row = db.scalar(
        select(CustomDatabase)
        .where(CustomDatabase.id == database_id, CustomDatabase.deleted_at.is_(None))
        .with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Custom database not found.")
    return row


def add_database_property(
    db: Session,
    database_id: uuid.UUID,
    payload: DatabasePropertyInput,
    *,
    if_match_version: int | None = None,
) -> DatabasePropertyRead:
    db_row = _lock_active_database(db, database_id)
    check_version_precondition(
        current_version=db_row.version,
        if_match_version=if_match_version,
    )
    baseline_version = db_row.version
    pkey = (payload.id or f"col-{uuid.uuid4().hex[:8]}").strip()
    if not pkey:
        raise DomainValidationError("Property key cannot be empty.")
    existing = db.scalar(
        select(CustomDatabaseProperty.id).where(
            CustomDatabaseProperty.database_id == database_id,
            CustomDatabaseProperty.property_key == pkey,
        )
    )
    if existing is not None:
        raise DomainConflictError(f"Property key '{pkey}' already exists in this database.")
    clean_name = payload.name.strip()
    if not clean_name:
        raise DomainValidationError("Property name cannot be empty.")
    rel_target = _normalize_relation_target(payload.type, payload.relation_target)
    opts = _normalize_options(payload.type, payload.options)
    max_ord = db.scalar(
        select(func.coalesce(func.max(CustomDatabaseProperty.sort_order), -1)).where(
            CustomDatabaseProperty.database_id == database_id
        )
    )
    prop = CustomDatabaseProperty(
        database_id=database_id,
        property_key=pkey,
        name=clean_name,
        property_type=payload.type,
        options_json=opts,
        relation_target=rel_target,
        width_px=payload.width,
        sort_order=payload.sort_order if payload.sort_order is not None else int(max_ord or -1) + 1,
    )
    db.add(prop)
    ensure_version_bumped(db, db_row, baseline_version=baseline_version)
    return _to_prop_read(prop)


def update_database_property(
    db: Session,
    database_id: uuid.UUID,
    property_key: str,
    payload: DatabasePropertyUpdate,
    *,
    if_match_version: int | None = None,
) -> DatabasePropertyRead:
    db_row = _lock_active_database(db, database_id)
    check_version_precondition(
        current_version=db_row.version,
        if_match_version=if_match_version,
    )
    baseline_version = db_row.version
    prop = db.scalar(
        select(CustomDatabaseProperty)
        .where(
            CustomDatabaseProperty.database_id == database_id,
            CustomDatabaseProperty.property_key == property_key,
        )
        .with_for_update()
    )
    if prop is None:
        raise EntityNotFoundError("Custom database property not found.")
    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        clean_name = payload.name.strip()
        if not clean_name:
            raise DomainValidationError("Property name cannot be empty.")
        prop.name = clean_name
    if "width" in fields:
        prop.width_px = payload.width
    if "sort_order" in fields and payload.sort_order is not None:
        prop.sort_order = payload.sort_order

    target_type = payload.type if ("type" in fields and payload.type is not None) else prop.property_type
    raw_rel = payload.relation_target if "relation_target" in fields else prop.relation_target
    if target_type != "relation" and "type" in fields and "relation_target" not in fields:
        raw_rel = None
    target_rel = _normalize_relation_target(target_type, raw_rel)
    target_opts = (
        _normalize_options(target_type, payload.options)
        if "options" in fields
        else (_normalize_options(target_type, prop.options_json) if target_type in OPTION_BASED_TYPES else None)
    )

    _apply_property_schema_change(
        db,
        database_id=database_id,
        prop=prop,
        new_type=target_type,
        new_options=target_opts,
        new_relation_target=target_rel,
        conversion_policy=payload.conversion_policy,
    )
    ensure_version_bumped(db, db_row, baseline_version=baseline_version)
    db.refresh(prop)
    return _to_prop_read(prop)


def reorder_database_properties(
    db: Session,
    database_id: uuid.UUID,
    payload: DatabasePropertyReorderRequest,
    *,
    if_match_version: int | None = None,
) -> list[DatabasePropertyRead]:
    db_row = _lock_active_database(db, database_id)
    check_version_precondition(
        current_version=db_row.version,
        if_match_version=if_match_version,
    )
    baseline_version = db_row.version
    props = list(
        db.scalars(
            select(CustomDatabaseProperty)
            .where(CustomDatabaseProperty.database_id == database_id)
            .order_by(CustomDatabaseProperty.sort_order.asc())
            .with_for_update()
        ).all()
    )
    by_key = {p.property_key: p for p in props}
    seen: set[str] = set()
    ordered: list[CustomDatabaseProperty] = []
    for key in payload.property_ids:
        if key not in by_key:
            raise DomainValidationError(f"Unknown property key '{key}' in reorder request.")
        if key not in seen:
            seen.add(key)
            ordered.append(by_key[key])
    for p in props:
        if p.property_key not in seen:
            ordered.append(p)
    for idx, p in enumerate(ordered):
        p.sort_order = idx
    ensure_version_bumped(db, db_row, baseline_version=baseline_version)
    return [_to_prop_read(p) for p in ordered]


def delete_database_property(
    db: Session,
    database_id: uuid.UUID,
    property_key: str,
    *,
    if_match_version: int | None = None,
) -> str:
    db_row = _lock_active_database(db, database_id)
    check_version_precondition(
        current_version=db_row.version,
        if_match_version=if_match_version,
    )
    baseline_version = db_row.version
    prop = db.scalar(
        select(CustomDatabaseProperty)
        .where(
            CustomDatabaseProperty.database_id == database_id,
            CustomDatabaseProperty.property_key == property_key,
        )
        .with_for_update()
    )
    if prop is None:
        raise EntityNotFoundError("Custom database property not found.")
    for v in db.scalars(
        select(CustomDatabaseView).where(CustomDatabaseView.database_id == database_id).with_for_update()
    ).all():
        if v.group_by_property_key == property_key:
            v.group_by_property_key = None
        if v.sort_by_property_key == property_key:
            v.sort_by_property_key = None
    db.delete(prop)
    ensure_version_bumped(db, db_row, baseline_version=baseline_version)
    return property_key


def list_database_records(
    db: Session,
    *,
    database_id: uuid.UUID,
    search: str | None = None,
    sort_by: str | None = None,
    sort_dir: str = "asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[DatabaseRecordRead], int]:
    row = db.scalar(
        select(CustomDatabase).where(CustomDatabase.id == database_id, CustomDatabase.deleted_at.is_(None))
    )
    if row is None:
        raise EntityNotFoundError("Custom database not found.")
    props = list(
        db.scalars(
            select(CustomDatabaseProperty)
            .where(CustomDatabaseProperty.database_id == database_id)
            .order_by(CustomDatabaseProperty.sort_order.asc())
        ).all()
    )
    base = select(CustomDatabaseRecord).where(CustomDatabaseRecord.database_id == database_id)
    ordered = base.order_by(CustomDatabaseRecord.sort_order, CustomDatabaseRecord.created_at.desc(),
                            CustomDatabaseRecord.id)
    query = (search or "").strip().lower()
    if not query and not sort_by:
        total = db.scalar(base.with_only_columns(func.count(), maintain_column_froms=True))
        records = list(db.scalars(ordered.limit(limit).offset(offset)))
    else:
        # Preserve Python text matching and sorting of heterogeneous cell values.
        # Stream projected cells and keep only IDs and sort keys until the page is known.
        props_by_id = {p.id: p for p in props}
        if sort_by and sort_by not in {p.property_key for p in props}:
            raise DomainValidationError(f"Unknown sortBy property key '{sort_by}'.")
        cell = CustomDatabaseRecordValue
        stmt = select(*cell.__table__.columns).where(cell.database_id == database_id)
        if not query:
            stmt = stmt.where(cell.property_id == next(p.id for p in props if p.property_key == sort_by))
        hits = set()
        keys = {}
        for value_row in db.execute(stmt.execution_options(yield_per=256)):
            prop = props_by_id.get(value_row.property_id)
            if prop is None:
                continue
            value = _extract_cell_value(value_row, prop)
            if query and value is not None and query in str(value).lower():
                hits.add(value_row.record_id)
            if sort_by and prop.property_key == sort_by and value is not None:
                keys[value_row.record_id] = (False, str(value or "").lower())
        ids = [rid for rid in db.scalars(ordered.with_only_columns(CustomDatabaseRecord.id))
               if not query or rid in hits]
        if sort_by:
            ids.sort(key=lambda rid: keys.get(rid, (True, "")), reverse=sort_dir == "desc")
        total = len(ids)
        page = ids[offset:offset + limit]
        by_id = {rec.id: rec for rec in db.scalars(base.where(CustomDatabaseRecord.id.in_(page)))}
        records = [by_id[rid] for rid in page if rid in by_id]
    return _hydrate_records(db, database_id=database_id, props=props, records=records), total


def create_database_record(
    db: Session, database_id: uuid.UUID, payload: DatabaseRecordCreate
) -> DatabaseRecordRead:
    _lock_active_database(db, database_id)
    props = list(
        db.scalars(
            select(CustomDatabaseProperty)
            .where(CustomDatabaseProperty.database_id == database_id)
            .order_by(CustomDatabaseProperty.sort_order.asc())
        ).all()
    )
    prop_by_key = {p.property_key: p for p in props}
    max_ord = db.scalar(
        select(func.coalesce(func.max(CustomDatabaseRecord.sort_order), -1)).where(
            CustomDatabaseRecord.database_id == database_id
        )
    )
    rec = CustomDatabaseRecord(
        id=payload.id or uuid.uuid4(),
        database_id=database_id,
        sort_order=payload.sort_order if payload.sort_order is not None else int(max_ord or -1) + 1,
    )
    db.add(rec)
    db.flush()

    for pk, raw_val in payload.values.items():
        prop = prop_by_key.get(pk)
        if prop is None:
            raise DomainValidationError(f"Unknown property key '{pk}'.")
        slots = _build_cell_slots(
            db,
            prop_type=prop.property_type,
            options=prop.options_json,
            relation_target=prop.relation_target,
            raw_val=raw_val,
            prop_label=prop.name,
        )
        if slots is not None:
            db.add(
                CustomDatabaseRecordValue(
                    database_id=database_id,
                    record_id=rec.id,
                    property_id=prop.id,
                    **slots,
                )
            )

    try:
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc
    db.refresh(rec)
    return _hydrate_records(db, database_id=database_id, props=props, records=[rec])[0]


def update_database_record(
    db: Session,
    database_id: uuid.UUID,
    record_id: uuid.UUID,
    payload: DatabaseRecordUpdate,
    *,
    if_match_version: int | None = None,
) -> DatabaseRecordRead:
    _lock_active_database(db, database_id)
    rec = db.scalar(
        select(CustomDatabaseRecord)
        .where(CustomDatabaseRecord.id == record_id, CustomDatabaseRecord.database_id == database_id)
        .with_for_update()
    )
    if rec is None:
        raise EntityNotFoundError("Custom database record not found.")
    check_version_precondition(
        current_version=rec.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = rec.version

    props = list(
        db.scalars(
            select(CustomDatabaseProperty)
            .where(CustomDatabaseProperty.database_id == database_id)
            .order_by(CustomDatabaseProperty.sort_order.asc())
        ).all()
    )
    prop_by_key = {p.property_key: p for p in props}

    if "sort_order" in payload.model_fields_set and payload.sort_order is not None:
        rec.sort_order = payload.sort_order

    if "values" in payload.model_fields_set:
        for pk, raw_val in payload.values.items():
            prop = prop_by_key.get(pk)
            if prop is None:
                raise DomainValidationError(f"Unknown property key '{pk}'.")
            slots = _build_cell_slots(
                db,
                prop_type=prop.property_type,
                options=prop.options_json,
                relation_target=prop.relation_target,
                raw_val=raw_val,
                prop_label=prop.name,
            )
            existing_cell = db.scalar(
                select(CustomDatabaseRecordValue).where(
                    CustomDatabaseRecordValue.record_id == rec.id,
                    CustomDatabaseRecordValue.property_id == prop.id,
                )
            )
            if slots is None:
                if existing_cell is not None:
                    db.delete(existing_cell)
            else:
                if existing_cell is not None:
                    db.delete(existing_cell)
                    db.flush()
                db.add(
                    CustomDatabaseRecordValue(
                        database_id=database_id,
                        record_id=rec.id,
                        property_id=prop.id,
                        **slots,
                    )
                )

    rec.updated_at = datetime.now(timezone.utc)
    try:
        ensure_version_bumped(db, rec, baseline_version=baseline_version)
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc
    return _hydrate_records(db, database_id=database_id, props=props, records=[rec])[0]


def update_database_cell(
    db: Session,
    database_id: uuid.UUID,
    record_id: uuid.UUID,
    property_key: str,
    value: Any,
    *,
    expected_version: int | None = None,
    if_match_version: int | None = None,
) -> DatabaseRecordRead:
    _lock_active_database(db, database_id)
    rec = db.scalar(
        select(CustomDatabaseRecord)
        .where(CustomDatabaseRecord.id == record_id, CustomDatabaseRecord.database_id == database_id)
        .with_for_update()
    )
    if rec is None:
        raise EntityNotFoundError("Custom database record not found.")
    check_version_precondition(
        current_version=rec.version,
        expected_version=expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = rec.version
    props = list(
        db.scalars(
            select(CustomDatabaseProperty)
            .where(CustomDatabaseProperty.database_id == database_id)
            .order_by(CustomDatabaseProperty.sort_order.asc())
        ).all()
    )
    prop = next((p for p in props if p.property_key == property_key), None)
    if prop is None:
        raise EntityNotFoundError(f"Property '{property_key}' not found in custom database.")

    slots = _build_cell_slots(
        db,
        prop_type=prop.property_type,
        options=prop.options_json,
        relation_target=prop.relation_target,
        raw_val=value,
        prop_label=prop.name,
    )
    db.execute(
        delete(CustomDatabaseRecordValue).where(
            CustomDatabaseRecordValue.record_id == rec.id,
            CustomDatabaseRecordValue.property_id == prop.id,
        )
    )
    db.flush()
    if slots is not None:
        db.add(
            CustomDatabaseRecordValue(
                database_id=database_id,
                record_id=rec.id,
                property_id=prop.id,
                **slots,
            )
        )
    rec.updated_at = datetime.now(timezone.utc)
    try:
        ensure_version_bumped(db, rec, baseline_version=baseline_version)
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc
    return _hydrate_records(db, database_id=database_id, props=props, records=[rec])[0]


def duplicate_database_record(
    db: Session, database_id: uuid.UUID, record_id: uuid.UUID
) -> DatabaseRecordRead:
    _lock_active_database(db, database_id)
    src = db.scalar(
        select(CustomDatabaseRecord).where(
            CustomDatabaseRecord.id == record_id,
            CustomDatabaseRecord.database_id == database_id,
        )
    )
    if src is None:
        raise EntityNotFoundError("Custom database record not found.")
    props = list(
        db.scalars(
            select(CustomDatabaseProperty)
            .where(CustomDatabaseProperty.database_id == database_id)
            .order_by(CustomDatabaseProperty.sort_order.asc())
        ).all()
    )
    max_ord = db.scalar(
        select(func.coalesce(func.max(CustomDatabaseRecord.sort_order), -1)).where(
            CustomDatabaseRecord.database_id == database_id
        )
    )
    copy_rec = CustomDatabaseRecord(
        id=uuid.uuid4(),
        database_id=database_id,
        sort_order=int(max_ord or -1) + 1,
    )
    db.add(copy_rec)
    db.flush()
    for cell in db.scalars(
        select(CustomDatabaseRecordValue).where(
            CustomDatabaseRecordValue.database_id == database_id,
            CustomDatabaseRecordValue.record_id == src.id,
        )
    ).all():
        db.add(
            CustomDatabaseRecordValue(
                database_id=database_id,
                record_id=copy_rec.id,
                property_id=cell.property_id,
                value_text=cell.value_text,
                value_number=cell.value_number,
                value_boolean=cell.value_boolean,
                value_date=cell.value_date,
                value_json=cell.value_json,
                value_relation_entity_type=cell.value_relation_entity_type,
                value_relation_entity_id=cell.value_relation_entity_id,
                value_attachment_id=cell.value_attachment_id,
            )
        )
    db.flush()
    db.refresh(copy_rec)
    return _hydrate_records(db, database_id=database_id, props=props, records=[copy_rec])[0]


def delete_database_record(
    db: Session,
    database_id: uuid.UUID,
    record_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> uuid.UUID:
    _lock_active_database(db, database_id)
    rec = db.scalar(
        select(CustomDatabaseRecord)
        .where(CustomDatabaseRecord.id == record_id, CustomDatabaseRecord.database_id == database_id)
        .with_for_update()
    )
    if rec is None:
        raise EntityNotFoundError("Custom database record not found.")
    check_version_precondition(
        current_version=rec.version,
        if_match_version=if_match_version,
    )
    db.delete(rec)
    db.flush()
    return record_id


def add_database_view(
    db: Session,
    database_id: uuid.UUID,
    payload: DatabaseViewInput,
    *,
    if_match_version: int | None = None,
) -> DatabaseViewRead:
    db_row = _lock_active_database(db, database_id)
    check_version_precondition(
        current_version=db_row.version,
        if_match_version=if_match_version,
    )
    baseline_version = db_row.version
    vkey = (payload.id or f"v-{uuid.uuid4().hex[:8]}").strip()
    existing = db.scalar(
        select(CustomDatabaseView.id).where(
            CustomDatabaseView.database_id == database_id,
            CustomDatabaseView.view_key == vkey,
        )
    )
    if existing is not None:
        raise DomainConflictError(f"View key '{vkey}' already exists in this database.")
    prop_keys = set(
        db.scalars(
            select(CustomDatabaseProperty.property_key).where(CustomDatabaseProperty.database_id == database_id)
        ).all()
    )
    _validate_view_property_keys(
        prop_keys=prop_keys,
        group_by=payload.group_by_property_id,
        sort_by=payload.sort_by_property_id,
    )
    max_ord = db.scalar(
        select(func.coalesce(func.max(CustomDatabaseView.sort_order), -1)).where(
            CustomDatabaseView.database_id == database_id
        )
    )
    v = CustomDatabaseView(
        database_id=database_id,
        view_key=vkey,
        name=payload.name.strip(),
        view_type=payload.type,
        group_by_property_key=payload.group_by_property_id,
        sort_by_property_key=payload.sort_by_property_id,
        sort_dir=payload.sort_dir,
        filter_text=payload.filter_text,
        sort_order=payload.sort_order if payload.sort_order is not None else int(max_ord or -1) + 1,
    )
    db.add(v)
    ensure_version_bumped(db, db_row, baseline_version=baseline_version)
    return _to_view_read(v)


def update_database_view(
    db: Session,
    database_id: uuid.UUID,
    view_key: str,
    payload: DatabaseViewUpdate,
    *,
    if_match_version: int | None = None,
) -> DatabaseViewRead:
    db_row = _lock_active_database(db, database_id)
    check_version_precondition(
        current_version=db_row.version,
        if_match_version=if_match_version,
    )
    baseline_version = db_row.version
    v = db.scalar(
        select(CustomDatabaseView)
        .where(CustomDatabaseView.database_id == database_id, CustomDatabaseView.view_key == view_key)
        .with_for_update()
    )
    if v is None:
        raise EntityNotFoundError("Custom database view not found.")
    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        v.name = payload.name.strip()
    if "type" in fields and payload.type is not None:
        v.view_type = payload.type
    if "group_by_property_id" in fields:
        v.group_by_property_key = payload.group_by_property_id
    if "sort_by_property_id" in fields:
        v.sort_by_property_key = payload.sort_by_property_id
    if "sort_dir" in fields:
        v.sort_dir = payload.sort_dir
    if "filter_text" in fields:
        v.filter_text = payload.filter_text
    if "sort_order" in fields and payload.sort_order is not None:
        v.sort_order = payload.sort_order

    prop_keys = set(
        db.scalars(
            select(CustomDatabaseProperty.property_key).where(CustomDatabaseProperty.database_id == database_id)
        ).all()
    )
    _validate_view_property_keys(
        prop_keys=prop_keys,
        group_by=v.group_by_property_key,
        sort_by=v.sort_by_property_key,
    )
    ensure_version_bumped(db, db_row, baseline_version=baseline_version)
    return _to_view_read(v)


def delete_database_view(
    db: Session,
    database_id: uuid.UUID,
    view_key: str,
    *,
    if_match_version: int | None = None,
) -> str:
    db_row = _lock_active_database(db, database_id)
    check_version_precondition(
        current_version=db_row.version,
        if_match_version=if_match_version,
    )
    baseline_version = db_row.version
    v = db.scalar(
        select(CustomDatabaseView)
        .where(CustomDatabaseView.database_id == database_id, CustomDatabaseView.view_key == view_key)
        .with_for_update()
    )
    if v is None:
        raise EntityNotFoundError("Custom database view not found.")
    db.delete(v)
    ensure_version_bumped(db, db_row, baseline_version=baseline_version)
    return view_key
