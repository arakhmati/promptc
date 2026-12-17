"""Exercise the candidate ECS with real component classes and callback systems."""

import importlib.util
import sys
import unittest
from dataclasses import dataclass


@dataclass(frozen=True)
class Position:
    x: int


@dataclass(frozen=True)
class Velocity:
    dx: int


class WorldTests(unittest.TestCase):
    def test_share_unchanged_rows(self):
        world, hero = ecs.add_entity(ecdb=ecs.create_ecdb(), components=[Position(2), Position(3)])
        world, beacon = ecs.add_entity(ecdb=world, components=[Position(6)])
        moved = ecs.add_component(ecdb=world, entity=hero, component=Position(4))
        self.assertEqual(world.entities[hero][Position], Position(3))
        self.assertIs(moved.entities[beacon], world.entities[beacon])
        with self.assertRaises(TypeError):
            world.entities[hero] = {}
        with self.assertRaises(TypeError):
            world.entities[beacon][Position] = Position(9)

    def test_fork_and_remove(self):
        empty = ecs.create_ecdb()
        start, hero = ecs.add_entity(ecdb=empty, components=[Position(3), "hero"])
        moved = ecs.add_component(ecdb=start, entity=hero, component=Position(4))
        hidden = ecs.remove_component(ecdb=start, entity=hero, component_type=Position)
        gone = ecs.remove_entity(ecdb=moved, entity=hero)
        fresh, other = ecs.add_entity(ecdb=gone)

        self.assertEqual([hero.unique_id, other.unique_id], [0, 1])
        self.assertEqual(list(ecs.query(ecdb=empty)), [])
        self.assertEqual(list(ecs.query(ecdb=start)), [(hero, (Position(3), "hero"))])
        self.assertEqual(list(ecs.query(ecdb=moved)), [(hero, (Position(4), "hero"))])
        self.assertEqual(list(ecs.query(ecdb=hidden)), [(hero, ("hero",))])
        self.assertIsNone(ecs.get_component(ecdb=hidden, entity=hero, component_type=Position))
        self.assertEqual(list(ecs.query(ecdb=gone)), [])
        self.assertEqual(list(ecs.query(ecdb=fresh)), [(other, ())])

    def test_query_projects_all_requested_types(self):
        world, a = ecs.add_entity(ecdb=ecs.create_ecdb(), components=[Position(2), Velocity(1), "hero"])
        world, b = ecs.add_entity(ecdb=world, components=[Position(3), Velocity(-1)])
        world, c = ecs.add_entity(ecdb=world, components=[Position(4)])
        world, d = ecs.add_entity(ecdb=world)
        types = [Velocity, Position]
        rows = ecs.query(ecdb=world, component_types=iter(types))
        self.assertEqual(list(rows), [(a, (Velocity(1), Position(2))), (b, (Velocity(-1), Position(3)))])
        heroes = ecs.query(ecdb=world, component_types=types,
                           filter_function=lambda row: row.get(str) == "hero")
        self.assertEqual(list(heroes), [(a, (Velocity(1), Position(2)))])
        self.assertEqual(list(ecs.query(ecdb=world, component_types=())),
                         [(entity, ()) for entity in (a, b, c, d)])

    def test_priority_barriers(self):
        start, hero = ecs.add_entity(ecdb=ecs.create_ecdb(), components=[Position(5)])
        empty = ecs.create_systems()
        schedule = empty
        for priority, name in [(9, "finish"), (1, "walk"), (1, "dash"), (1, "walk")]:
            schedule = ecs.add_system(systems=schedule, priority=priority, system=name)
        self.assertEqual(list(ecs.get_systems_by_priority(systems=empty)), [])
        self.assertEqual(list(ecs.get_systems_by_priority(systems=schedule)),
                         [("walk", "dash"), ("finish",)])

        trace = []

        def plan(*, ecdb, system):
            x = ecs.get_component(ecdb=ecdb, entity=hero, component_type=Position).x
            trace.append((system, x))
            yield Position(x + {"walk": 1, "dash": 3, "finish": 2}[system])
            trace.append(("done", system))

        def apply(*, ecdb, action):
            trace.append(("apply", action.x))
            return ecs.add_component(ecdb=ecdb, entity=hero, component=action)

        end = ecs.process_systems(ecdb=start, systems=schedule, process_system=plan, process_action=apply)
        self.assertEqual(trace, [
            ("walk", 5), ("done", "walk"), ("dash", 5), ("done", "dash"),
            ("apply", 6), ("apply", 8), ("finish", 8), ("done", "finish"), ("apply", 10),
        ])
        self.assertEqual(ecs.get_component(ecdb=end, entity=hero, component_type=Position), Position(10))
        self.assertEqual(ecs.get_component(ecdb=start, entity=hero, component_type=Position), Position(5))

    def test_move_then_retire_one_per_tick(self):
        """Revisit the ten-entity scenario from arakhmati/ecs with nonzero motion."""
        world = ecs.create_ecdb()
        for i in range(10):
            world, _ = ecs.add_entity(ecdb=world, components=[Position(i), Velocity(2)])

        def move(ecdb):
            for entity, (pos, velocity) in ecs.query(ecdb=ecdb, component_types=[Position, Velocity]):
                yield entity, Position(pos.x + velocity.dx)
                yield entity, Velocity(0)

        def retire(ecdb):
            entity, _ = next(iter(ecs.query(ecdb=ecdb)))
            yield entity, None

        def apply(*, ecdb, action):
            entity, value = action
            if value is None:
                return ecs.remove_entity(ecdb=ecdb, entity=entity)
            return ecs.add_component(ecdb=ecdb, entity=entity, component=value)

        schedule = ecs.add_system(systems=ecs.create_systems(), priority=0, system=move)
        schedule = ecs.add_system(systems=schedule, priority=1, system=retire)
        for tick in range(1, 11):
            world = ecs.process_systems(ecdb=world, systems=schedule, process_action=apply,
                                        process_system=lambda system, ecdb: system(ecdb))
            self.assertEqual(len(world), 10 - tick)
            self.assertEqual(list(ecs.query(ecdb=world)), [
                (ecs.Entity(unique_id=i), (Position(i + 2), Velocity(0))) for i in range(tick, 10)
            ])


if __name__ == "__main__":
    spec = importlib.util.spec_from_file_location("ecs_candidate", sys.argv[1])
    ecs = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = ecs
    spec.loader.exec_module(ecs)
    unittest.main(argv=[sys.argv[0]])
