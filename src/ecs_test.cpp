#include "ecs.hpp"
#include <algorithm>
#include <any>
#include <cassert>
#include <iostream>
#include <string>
#include <typeindex>
#include <vector>

using namespace ecs;
struct Position { int x; };
struct Velocity { int dx; };

void test_snapshots_and_queries() {
    auto [start, hero] = add_entity(create_ecdb(), {Position{1}, Position{2}, Velocity{3}, "hero"});
    auto [world, beacon] = add_entity(start, {Position{4}});
    auto updated = add_component(world, hero, Position{8});
    assert(get_component<Position>(world, hero)->x == 2);
    assert(get_component<Position>(updated, hero)->x == 8);
    assert(world.entities->at(beacon) == updated.entities->at(beacon));
    auto hidden = remove_component<Position>(updated, hero);
    assert(!get_component<Position>(hidden, hero));
    auto gone = remove_entity(hidden, hero);
    assert(!get_component<Velocity>(gone, hero));
    assert(add_entity(gone).entity.unique_id == 2);
    const std::vector<std::type_index> types{typeid(Velocity), typeid(Position)};
    auto moving = query(world, types, [](const auto& row) {
        return std::ranges::any_of(row, [](const auto& value) { return value.type() == typeid(const char*); });
    });
    assert(moving.size() == 1 && moving[0].first == hero);
    assert(std::any_cast<Velocity>(moving[0].second[0]).dx == 3);
    assert(std::any_cast<Position>(moving[0].second[1]).x == 2);
    auto empty = query(world, std::vector<std::type_index>{});
    assert(empty.size() == 2 && empty[0].second.empty());
    assert(query(world)[0].second.size() == 3);
}

void test_priorities() {
    auto [world, hero] = add_entity(create_ecdb(), {Position{5}});
    auto schedule = create_systems<int>();
    schedule = add_system(schedule, 2, 9);
    schedule = add_system(schedule, 1, 1);
    schedule = add_system(schedule, 3, 1);
    schedule = add_system(schedule, 1, 1);
    assert((get_systems_by_priority(schedule) == std::vector<std::vector<int>>{{1, 3}, {2}}));
    std::vector<int> trace;
    auto plan = [&](const auto& db, int system) {
        auto x = get_component<Position>(db, hero)->x;
        trace.push_back(x);
        return std::vector<Position>{{x + system}};
    };
    auto apply = [&](const auto& db, Position p) {
        trace.push_back(-p.x);
        return add_component(db, hero, p);
    };
    auto end = process_systems(world, schedule, plan, apply);
    assert((trace == std::vector<int>{5, 5, -6, -8, 8, -10}));
    assert(get_component<Position>(end, hero)->x == 10);
}

void test_motion() {
    auto world = create_ecdb();
    for (int i = 0; i < 10; ++i)
        world = add_entity(world, {Position{i}, Velocity{2}}).ecdb;
    auto tick = add_system(add_system(create_systems<int>(), 0, 0), 1, 1);
    auto plan = [](const auto& db, int system) {
        std::vector<std::pair<Entity, std::any>> actions;
        if (system == 0) {
            const std::vector<std::type_index> types{typeid(Position), typeid(Velocity)};
            for (const auto& [id, row] : query(db, types)) {
                actions.emplace_back(id, Position{std::any_cast<Position>(row[0]).x + std::any_cast<Velocity>(row[1]).dx});
                actions.emplace_back(id, Velocity{0});
            }
        } else {
            actions.emplace_back(query(db).front().first, std::any{});
        }
        return actions;
    };
    auto apply = [](const auto& db, const auto& action) {
        return action.second.has_value() ? add_component(db, action.first, action.second)
                                         : remove_entity(db, action.first);
    };
    for (std::size_t i = 1; i <= 10; ++i) {
        world = process_systems(world, tick, plan, apply);
        assert(world.size() == 10 - i);
        for (const auto& [id, row] : query(world)) {
            assert(id.unique_id >= i);
            assert(std::any_cast<Position>(row[0]).x == int(id.unique_id) + 2);
            assert(std::any_cast<Velocity>(row[1]).dx == 0);
        }
    }
}

// Small command interface used by ecs.native.py to replay the specification.
int main(int argc, char** argv) {
    if (argc == 1) {
        test_snapshots_and_queries();
        test_priorities();
        test_motion();
        return 0;
    }
    const std::string command = argv[1];
    if (command == "create_ecdb") {
        std::cout << create_ecdb().next_id;
    } else if (command == "add_entity") {
        auto db = create_ecdb();
        db.next_id = std::stoull(argv[2]);
        std::vector<std::any> row;
        for (int i = 3; i < argc; ++i) {
            if (argv[i][0] == 'i') row.emplace_back(std::stoll(argv[i] + 1));
            else row.emplace_back(std::string(argv[i] + 1));
        }
        auto result = add_entity(db, row);
        std::cout << result.entity.unique_id << ' ' << result.ecdb.next_id;
    } else if (command == "create_systems" || command == "add_system") {
        auto schedule = create_systems<int>();
        for (int i = 2; i < argc; i += 2)
            schedule = add_system(schedule, std::stoi(argv[i + 1]), std::stoi(argv[i]));
        for (const auto& [priority, group] : schedule.groups) {
            std::cout << priority;
            for (int item : group) std::cout << ' ' << item;
            std::cout << '\n';
        }
    } else return 1;
}
