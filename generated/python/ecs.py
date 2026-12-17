"""Immutable entity snapshots and priority-ordered systems for small games."""

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Generic, NamedTuple, TypeVar

__all__ = (
    "Entity", "EntityComponentDatabase", "AddedEntity", "Systems", "create_ecdb",
    "add_entity", "remove_entity", "add_component", "get_component", "remove_component",
    "query", "create_systems", "add_system", "get_systems_by_priority", "process_systems",
)


_Component = TypeVar("_Component")
_System = TypeVar("_System")
_Row = Mapping[type, _Component]


@dataclass(frozen=True)
class Entity:
    unique_id: int


@dataclass(frozen=True)
class EntityComponentDatabase(Generic[_Component]):
    next_id: int = 0
    entities: Mapping[Entity, _Row[_Component]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Take ownership of caller-supplied rows. Edits already supply a frozen map.
        if not isinstance(self.entities, MappingProxyType):
            rows = {e: MappingProxyType(dict(row)) for e, row in self.entities.items()}
            object.__setattr__(self, "entities", MappingProxyType(rows))

    def __len__(self) -> int:
        return len(self.entities)


class AddedEntity(NamedTuple):
    ecdb: EntityComponentDatabase
    entity: Entity


@dataclass(frozen=True)
class Systems(Generic[_System]):
    groups: tuple[tuple[int, tuple[_System, ...]], ...] = ()

    def __post_init__(self) -> None:
        # Freeze both levels even when a caller supplied lists.
        groups = tuple((priority, tuple(group)) for priority, group in self.groups)
        object.__setattr__(self, "groups", groups)


def create_ecdb() -> EntityComponentDatabase:
    return EntityComponentDatabase()


def _edit(ecdb, entity, row, *, next_id=None):
    # Copy the entity index once. All unaffected rows retain their identity.
    rows = ecdb.entities.copy()
    if row is None:
        del rows[entity]
    else:
        rows[entity] = MappingProxyType(row)
    return EntityComponentDatabase(
        ecdb.next_id if next_id is None else next_id, MappingProxyType(rows)
    )


def add_entity(ecdb: EntityComponentDatabase, components: Iterable[Any] | None = None) -> AddedEntity:
    entity = Entity(ecdb.next_id)
    row = {} if components is None else {type(c): c for c in components}
    return AddedEntity(_edit(ecdb, entity, row, next_id=ecdb.next_id + 1), entity)


def remove_entity(ecdb: EntityComponentDatabase, entity: Entity) -> EntityComponentDatabase:
    return _edit(ecdb, entity, None)


def add_component(ecdb: EntityComponentDatabase, entity: Entity, component: Any) -> EntityComponentDatabase:
    row = ecdb.entities[entity].copy()
    row[type(component)] = component
    return _edit(ecdb, entity, row)


def get_component(ecdb: EntityComponentDatabase, entity: Entity, component_type: type) -> Any | None:
    return ecdb.entities.get(entity, {}).get(component_type)


def remove_component(ecdb: EntityComponentDatabase, entity: Entity, component_type: type) -> EntityComponentDatabase:
    row = ecdb.entities[entity].copy()
    del row[component_type]
    return _edit(ecdb, entity, row)


def query(
    ecdb: EntityComponentDatabase,
    component_types: Iterable[type] | None = None,
    filter_function: Callable[[_Row[Any]], bool] | None = None,
) -> Iterator[tuple[Entity, tuple[Any, ...]]]:
    requested = None if component_types is None else tuple(component_types)
    for entity, row in ecdb.entities.items():
        if requested is not None and any(key not in row for key in requested):
            continue
        if filter_function is not None and not filter_function(row):
            continue
        yield entity, tuple(row.values()) if requested is None else tuple(row[key] for key in requested)


def create_systems() -> Systems:
    return Systems()


def add_system(systems: Systems, system: Any, priority: int) -> Systems:
    groups = dict(systems.groups)
    peers = groups.get(priority, ())
    if system in peers:
        return systems
    groups[priority] = peers + (system,)
    return Systems(tuple(sorted(groups.items())))


def get_systems_by_priority(systems: Systems) -> Iterator[tuple[Any, ...]]:
    for _, group in systems.groups:
        yield group


def process_systems(
    ecdb: EntityComponentDatabase,
    systems: Systems,
    process_system: Callable[[EntityComponentDatabase, Any], Iterable[Any]],
    process_action: Callable[[EntityComponentDatabase, Any], EntityComponentDatabase],
) -> EntityComponentDatabase:
    for group in get_systems_by_priority(systems):
        # Exhaust every planner before running even the first action in the group.
        actions = []
        for system in group:
            actions.extend(process_system(ecdb=ecdb, system=system))
        for action in actions:
            ecdb = process_action(ecdb=ecdb, action=action)
    return ecdb
