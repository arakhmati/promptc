//! Immutable ECS snapshots. Each edit shares the other entities' component rows.
use std::any::{Any, TypeId};
use std::collections::BTreeMap;
use std::rc::Rc;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct Entity {
    pub unique_id: usize,
}

pub type Row = Vec<Rc<dyn Any>>;
type Entities = BTreeMap<Entity, Rc<Row>>;

#[derive(Clone, Default)]
pub struct EntityComponentDatabase {
    pub next_id: usize,
    entities: Rc<Entities>,
}

impl EntityComponentDatabase {
    pub fn len(&self) -> usize {
        self.entities.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entities.is_empty()
    }

    pub fn entities(&self) -> &Entities {
        &self.entities
    }

    fn edit(&self, entity: Entity, row: Option<Row>) -> Self {
        let mut next = self.clone();
        let index = Rc::make_mut(&mut next.entities);
        match row {
            Some(row) => index.insert(entity, Rc::new(row)),
            None => index.remove(&entity),
        };
        next
    }
}

pub struct AddedEntity {
    pub ecdb: EntityComponentDatabase,
    pub entity: Entity,
}

pub fn create_ecdb() -> EntityComponentDatabase {
    EntityComponentDatabase::default()
}

fn put(row: &mut Row, value: Rc<dyn Any>) {
    let kind = value.as_ref().type_id();
    if let Some(index) = row.iter().position(|v| v.as_ref().type_id() == kind) {
        row[index] = value;
    } else {
        row.push(value);
    }
}

pub fn add_entity(ecdb: &EntityComponentDatabase, components: Row) -> AddedEntity {
    let entity = Entity { unique_id: ecdb.next_id };
    let mut row = Row::new();
    for component in components {
        put(&mut row, component);
    }
    let mut next = ecdb.edit(entity, Some(row));
    next.next_id += 1;
    AddedEntity { ecdb: next, entity }
}

pub fn remove_entity(ecdb: &EntityComponentDatabase, entity: Entity) -> EntityComponentDatabase {
    ecdb.edit(entity, None)
}

pub fn add_component<T: Any>(
    ecdb: &EntityComponentDatabase, entity: Entity, component: T,
) -> EntityComponentDatabase {
    let mut row = (*ecdb.entities[&entity]).clone();
    put(&mut row, Rc::new(component));
    ecdb.edit(entity, Some(row))
}

pub fn find<T: Any>(row: &Row) -> Option<&T> {
    row.iter().find_map(|value| value.downcast_ref::<T>())
}

pub fn get_component<T: Any>(ecdb: &EntityComponentDatabase, entity: Entity) -> Option<&T> {
    find(ecdb.entities.get(&entity)?)
}

pub fn remove_component<T: Any>(
    ecdb: &EntityComponentDatabase, entity: Entity,
) -> EntityComponentDatabase {
    let mut row = (*ecdb.entities[&entity]).clone();
    row.retain(|value| !value.is::<T>());
    ecdb.edit(entity, Some(row))
}

/// None requests every component in insertion order. Some(&[]) projects empty rows.
pub fn query<'a>(
    ecdb: &'a EntityComponentDatabase,
    component_types: Option<&'a [TypeId]>,
    filter_function: Option<&'a dyn Fn(&Row) -> bool>,
) -> impl Iterator<Item = (Entity, Row)> + 'a {
    ecdb.entities.iter().filter_map(move |(&id, row)| {
        let projection = match component_types {
            None => row.as_ref().clone(),
            Some(types) => types.iter().map(|kind| {
                row.iter().find(|v| v.as_ref().type_id() == *kind).cloned()
            }).collect::<Option<Row>>()?,
        };
        if filter_function.is_some_and(|filter| !filter(row)) {
            return None;
        }
        Some((id, projection))
    })
}

#[derive(Clone)]
pub struct Systems<S> {
    pub groups: BTreeMap<i32, Vec<S>>,
}

pub fn create_systems<S>() -> Systems<S> {
    Systems { groups: BTreeMap::new() }
}

pub fn add_system<S: Clone + PartialEq>(
    systems: &Systems<S>, system: S, priority: i32,
) -> Systems<S> {
    let mut next = systems.clone();
    let group = next.groups.entry(priority).or_default();
    if !group.contains(&system) {
        group.push(system);
    }
    next
}

pub fn get_systems_by_priority<S>(systems: &Systems<S>) -> impl Iterator<Item = &[S]> {
    systems.groups.values().map(Vec::as_slice)
}

pub fn process_systems<S, I, P, F>(
    ecdb: &EntityComponentDatabase, systems: &Systems<S>, mut process_system: P,
    mut process_action: F,
) -> EntityComponentDatabase
where
    I: IntoIterator,
    P: FnMut(&EntityComponentDatabase, &S) -> I,
    F: FnMut(&EntityComponentDatabase, I::Item) -> EntityComponentDatabase,
{
    let mut world = ecdb.clone();
    for group in get_systems_by_priority(systems) {
        // Each planner sees the same world before any action runs.
        let mut actions = Vec::new();
        for system in group {
            actions.extend(process_system(&world, system));
        }
        for action in actions {
            world = process_action(&world, action);
        }
    }
    world
}
