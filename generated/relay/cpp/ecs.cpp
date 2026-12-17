#include "ecs.hpp"

namespace ecs {
namespace {
using detail::Entities;
using detail::Row;

auto locate(const Row& row, std::type_index type) {
    return std::find_if(row.begin(), row.end(),
                        [type](const std::any& value) { return type == value.type(); });
}

void put(Row& row, std::any value) {
    auto it = locate(row, value.type());
    if (it == row.end()) row.push_back(std::move(value));
    else row[it - row.begin()] = std::move(value);
}

EntityComponentDatabase edit(const EntityComponentDatabase& db, Entity entity,
                             std::optional<Row> row) {
    auto index = std::make_shared<Entities>(*db.entities);
    if (row) (*index)[entity] = std::make_shared<const Row>(std::move(*row));
    else index->erase(entity);
    return {db.next_id, std::move(index)};
}
} // namespace

bool Entity::operator<(Entity other) const { return unique_id < other.unique_id; }
bool Entity::operator==(Entity other) const { return unique_id == other.unique_id; }
std::size_t EntityComponentDatabase::size() const { return entities->size(); }

const std::any* EntityComponentDatabase::find(Entity entity, std::type_index type) const {
    auto it = entities->find(entity);
    if (it == entities->end()) return nullptr;
    const auto& row = *it->second;
    auto value = locate(row, type);
    return value == row.end() ? nullptr : &*value;
}

EntityComponentDatabase EntityComponentDatabase::without(Entity entity, std::type_index type) const {
    Row row = *entities->at(entity);
    auto it = locate(row, type);
    if (it != row.end()) row.erase(it);
    return edit(*this, entity, std::move(row));
}

EntityComponentDatabase create_ecdb() { return {}; }

AddedEntity add_entity(const EntityComponentDatabase& ecdb, Row components) {
    Entity entity{ecdb.next_id};
    Row row;
    for (auto& value : components) put(row, std::move(value));
    auto updated = edit(ecdb, entity, std::move(row));
    ++updated.next_id;
    return {updated, entity};
}

EntityComponentDatabase remove_entity(const EntityComponentDatabase& ecdb, Entity entity) {
    return edit(ecdb, entity, std::nullopt);
}

EntityComponentDatabase add_component(const EntityComponentDatabase& ecdb,
                                       Entity entity, std::any component) {
    Row row = *ecdb.entities->at(entity);
    put(row, std::move(component));
    return edit(ecdb, entity, std::move(row));
}

std::vector<std::pair<Entity, Row>> query(
    const EntityComponentDatabase& ecdb,
    std::optional<std::vector<std::type_index>> component_types,
    const std::function<bool(const Row&)>& filter_function) {
    std::vector<std::pair<Entity, Row>> result;
    for (const auto& [id, row] : *ecdb.entities) {
        Row projection;
        if (component_types) {
            for (auto type : *component_types) {
                auto it = locate(*row, type);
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
} // namespace ecs
