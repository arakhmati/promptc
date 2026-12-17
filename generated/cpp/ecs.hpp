#pragma once

// Type-erased components keep this library independent of any particular game.
// A new snapshot copies the entity index and shares all unaffected rows.
#include <algorithm>
#include <any>
#include <cstddef>
#include <functional>
#include <iterator>
#include <map>
#include <memory>
#include <optional>
#include <typeindex>
#include <type_traits>
#include <utility>
#include <vector>

namespace ecs {
struct Entity {
    std::size_t unique_id;
    bool operator<(Entity other) const { return unique_id < other.unique_id; }
    bool operator==(Entity other) const { return unique_id == other.unique_id; }
};

namespace detail {
using Row = std::vector<std::any>;
using Entities = std::map<Entity, std::shared_ptr<const Row>>;

} // namespace detail

struct EntityComponentDatabase {
    std::size_t next_id = 0;
    std::shared_ptr<const detail::Entities> entities = std::make_shared<const detail::Entities>();
    std::size_t size() const { return entities->size(); }
};

struct AddedEntity {
    EntityComponentDatabase ecdb;
    Entity entity;
};

inline EntityComponentDatabase create_ecdb() { return {}; }

namespace detail {
inline auto locate(const Row& row, std::type_index type) {
    return std::find_if(row.begin(), row.end(),
                        [type](const std::any& value) { return type == value.type(); });
}

template<class T>
const T* find(const Row& row) {
    auto it = locate(row, typeid(T));
    return it == row.end() ? nullptr : std::any_cast<T>(&*it);
}

inline void put(Row& row, std::any value) {
    auto it = locate(row, value.type());
    if (it == row.end()) row.push_back(std::move(value));
    else row[it - row.begin()] = std::move(value);
}

inline EntityComponentDatabase edit(const EntityComponentDatabase& db, Entity entity,
                                    std::optional<Row> row) {
    auto index = std::make_shared<Entities>(*db.entities);
    if (row) (*index)[entity] = std::make_shared<const Row>(std::move(*row));
    else index->erase(entity);
    return {db.next_id, std::move(index)};
}

} // namespace detail

inline AddedEntity add_entity(const EntityComponentDatabase& ecdb, detail::Row components = {}) {
    Entity entity{ecdb.next_id};
    detail::Row row;
    for (auto& value : components) detail::put(row, std::move(value));
    auto updated = detail::edit(ecdb, entity, std::move(row));
    ++updated.next_id;
    return {updated, entity};
}

inline EntityComponentDatabase remove_entity(const EntityComponentDatabase& ecdb, Entity entity) {
    return detail::edit(ecdb, entity, std::nullopt);
}

inline EntityComponentDatabase add_component(const EntityComponentDatabase& ecdb,
                                             Entity entity, std::any component) {
    detail::Row row = *ecdb.entities->at(entity);
    detail::put(row, std::move(component));
    return detail::edit(ecdb, entity, std::move(row));
}

template<class T>
const T* get_component(const EntityComponentDatabase& ecdb, Entity entity) {
    auto it = ecdb.entities->find(entity);
    return it == ecdb.entities->end() ? nullptr : detail::find<T>(*it->second);
}

template<class T>
EntityComponentDatabase remove_component(const EntityComponentDatabase& ecdb, Entity entity) {
    detail::Row row = *ecdb.entities->at(entity);
    auto it = detail::locate(row, typeid(T));
    if (it != row.end()) row.erase(it);
    return detail::edit(ecdb, entity, std::move(row));
}

inline std::vector<std::pair<Entity, detail::Row>> query(
    const EntityComponentDatabase& ecdb,
    std::optional<std::vector<std::type_index>> component_types = std::nullopt,
    const std::function<bool(const detail::Row&)>& filter_function = {}) {
    std::vector<std::pair<Entity, detail::Row>> result;
    for (const auto& [id, row] : *ecdb.entities) {
        detail::Row projection;
        if (component_types) {
            for (auto type : *component_types) {
                auto it = detail::locate(*row, type);
                if (it == row->end()) break;
                projection.push_back(*it);
            }
            if (projection.size() != component_types->size()) continue;
        } else {
            projection = *row;
        }
        if (!filter_function || filter_function(*row))
            result.emplace_back(id, std::move(projection));
    }
    return result;
}

template<class S>
struct Systems {
    std::map<int, std::vector<S>> groups;
};

template<class S>
Systems<S> create_systems() { return {}; }

template<class S>
Systems<S> add_system(Systems<S> systems, S system, int priority) {
    auto& group = systems.groups[priority];
    if (std::find(group.begin(), group.end(), system) == group.end())
        group.push_back(std::move(system));
    return systems;
}

template<class S>
std::vector<std::vector<S>> get_systems_by_priority(const Systems<S>& systems) {
    std::vector<std::vector<S>> groups;
    for (const auto& entry : systems.groups) groups.push_back(entry.second);
    return groups;
}

template<class S, class Plan, class Apply>
EntityComponentDatabase process_systems(EntityComponentDatabase ecdb, const Systems<S>& systems,
                                        Plan process_system, Apply process_action) {
    using Batch = std::invoke_result_t<Plan&, const EntityComponentDatabase&, const S&>;
    for (const auto& entry : systems.groups) {
        // A priority boundary separates observation from action.
        std::vector<typename Batch::value_type> actions;
        for (const S& system : entry.second) {
            auto batch = process_system(std::as_const(ecdb), system);
            std::move(batch.begin(), batch.end(), std::back_inserter(actions));
        }
        for (auto& action : actions)
            ecdb = process_action(std::as_const(ecdb), std::move(action));
    }
    return ecdb;
}
} // namespace ecs
