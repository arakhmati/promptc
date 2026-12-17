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
    bool operator<(Entity other) const;
    bool operator==(Entity other) const;
};

namespace detail {
using Row = std::vector<std::any>;
using Entities = std::map<Entity, std::shared_ptr<const Row>>;
} // namespace detail

struct EntityComponentDatabase {
    std::size_t next_id = 0;
    std::shared_ptr<const detail::Entities> entities = std::make_shared<const detail::Entities>();
    std::size_t size() const;

private:
    const std::any* find(Entity, std::type_index) const;
    EntityComponentDatabase without(Entity, std::type_index) const;
    template<class T> friend const T* get_component(const EntityComponentDatabase&, Entity);
    template<class T> friend EntityComponentDatabase remove_component(const EntityComponentDatabase&, Entity);
};

struct AddedEntity {
    EntityComponentDatabase ecdb;
    Entity entity;
};

EntityComponentDatabase create_ecdb();
AddedEntity add_entity(const EntityComponentDatabase& ecdb, detail::Row components = {});
EntityComponentDatabase remove_entity(const EntityComponentDatabase& ecdb, Entity entity);
EntityComponentDatabase add_component(const EntityComponentDatabase& ecdb, Entity entity, std::any component);

template<class T>
const T* get_component(const EntityComponentDatabase& ecdb, Entity entity) {
    return std::any_cast<T>(ecdb.find(entity, typeid(T)));
}

template<class T>
EntityComponentDatabase remove_component(const EntityComponentDatabase& ecdb, Entity entity) {
    return ecdb.without(entity, typeid(T));
}

std::vector<std::pair<Entity, detail::Row>> query(
    const EntityComponentDatabase& ecdb,
    std::optional<std::vector<std::type_index>> component_types = std::nullopt,
    const std::function<bool(const detail::Row&)>& filter_function = {});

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
