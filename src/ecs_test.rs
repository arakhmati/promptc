mod ecs;
use ecs::*;
use std::any::{Any, TypeId};
use std::cell::RefCell;
use std::env;
use std::rc::Rc;

struct Position(i32);
struct Velocity(i32);

fn test_snapshots_and_queries() {
    let start = add_entity(&create_ecdb(), vec![
        Rc::new(Position(1)), Rc::new(Position(2)), Rc::new(Velocity(3)), Rc::new("hero"),
    ]);
    let hero = start.entity;
    let AddedEntity { ecdb: world, entity: beacon } =
        add_entity(&start.ecdb, vec![Rc::new(Position(4))]);
    let updated = add_component(&world, hero, Position(8));
    assert_eq!(get_component::<Position>(&world, hero).unwrap().0, 2);
    assert_eq!(get_component::<Position>(&updated, hero).unwrap().0, 8);
    assert!(Rc::ptr_eq(&world.entities()[&beacon], &updated.entities()[&beacon]));
    let hidden = remove_component::<Position>(&updated, hero);
    assert!(get_component::<Position>(&hidden, hero).is_none());
    let gone = remove_entity(&hidden, hero);
    assert!(get_component::<Velocity>(&gone, hero).is_none());
    assert_eq!(add_entity(&gone, vec![]).entity.unique_id, 2);
    let types = [TypeId::of::<Velocity>(), TypeId::of::<Position>()];
    let moving: Vec<_> = query(&world, Some(&types), Some(&|row| row.iter().any(|v| v.is::<&str>()))).collect();
    assert_eq!(moving.len(), 1);
    assert_eq!(moving[0].0, hero);
    assert_eq!(moving[0].1[0].downcast_ref::<Velocity>().unwrap().0, 3);
    assert_eq!(moving[0].1[1].downcast_ref::<Position>().unwrap().0, 2);
    assert_eq!(query(&world, Some(&[]), None).filter(|(_, row)| row.is_empty()).count(), 2);
    assert_eq!(query(&world, None, None).next().unwrap().1.len(), 3);
}

fn test_priorities() {
    let AddedEntity { ecdb: world, entity: hero } =
        add_entity(&create_ecdb(), vec![Rc::new(Position(5))]);
    let mut schedule = create_systems();
    for (system, priority) in [(2, 9), (1, 1), (3, 1), (1, 1)] {
        schedule = add_system(&schedule, system, priority);
    }
    assert_eq!(get_systems_by_priority(&schedule).collect::<Vec<_>>(), [&[1, 3][..], &[2]]);
    let trace = RefCell::new(vec![]);
    let end = process_systems(
        &world, &schedule,
        |db, system| {
            let x = get_component::<Position>(db, hero).unwrap().0;
            trace.borrow_mut().push(x);
            vec![Position(x + system)]
        },
        |db, p| {
            trace.borrow_mut().push(-p.0);
            add_component(db, hero, p)
        },
    );
    assert_eq!(*trace.borrow(), [5, 5, -6, -8, 8, -10]);
    assert_eq!(get_component::<Position>(&end, hero).unwrap().0, 10);
}

fn test_motion() {
    let mut world = create_ecdb();
    for i in 0..10 {
        world = add_entity(&world, vec![Rc::new(Position(i)), Rc::new(Velocity(2))]).ecdb;
    }
    let tick = add_system(&add_system(&create_systems(), 0, 0), 1, 1);
    for turn in 1..=10 {
        world = process_systems(
            &world, &tick,
            |db, &system| {
                if system == 1 {
                    return vec![(query(db, None, None).next().unwrap().0, None)];
                }
                let types = [TypeId::of::<Position>(), TypeId::of::<Velocity>()];
                query(db, Some(&types), None).map(|(id, row)| {
                    let x = row[0].downcast_ref::<Position>().unwrap().0 + row[1].downcast_ref::<Velocity>().unwrap().0;
                    (id, Some(Position(x)))
                }).collect()
            },
            |db, (id, pos)| match pos {
                Some(p) => add_component(&add_component(db, id, p), id, Velocity(0)),
                None => remove_entity(db, id),
            },
        );
        assert_eq!(world.len(), 10 - turn);
        for (id, row) in query(&world, None, None) {
            assert!(id.unique_id >= turn);
            assert_eq!(row[0].downcast_ref::<Position>().unwrap().0, id.unique_id as i32 + 2);
            assert_eq!(row[1].downcast_ref::<Velocity>().unwrap().0, 0);
        }
    }
    assert!(world.is_empty());
}

// Small command interface used by ecs.native.py to replay the specification.
fn main() {
    let args: Vec<String> = env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        None => {
            test_snapshots_and_queries();
            test_priorities();
            test_motion();
        }
        Some("create_ecdb") => print!("{}", create_ecdb().next_id),
        Some("add_entity") => {
            let mut db = create_ecdb();
            db.next_id = args[1].parse().unwrap();
            let mut row: Vec<Rc<dyn Any>> = Vec::new();
            for text in &args[2..] {
                if let Some(number) = text.strip_prefix('i') {
                    row.push(Rc::new(number.parse::<i64>().unwrap()));
                } else {
                    row.push(Rc::new(text[1..].to_string()));
                }
            }
            let result = add_entity(&db, row);
            print!("{} {}", result.entity.unique_id, result.ecdb.next_id);
        }
        Some("create_systems" | "add_system") => {
            let mut systems = create_systems::<i32>();
            for pair in args[1..].chunks_exact(2) {
                systems = add_system(&systems, pair[1].parse().unwrap(), pair[0].parse().unwrap());
            }
            for (priority, group) in systems.groups {
                print!("{priority}");
                for item in group {
                    print!(" {item}");
                }
                println!();
            }
        }
        _ => panic!("unknown ECS command"),
    }
}
