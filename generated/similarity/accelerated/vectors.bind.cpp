#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <utility>
#include <vector>
#include "vectors.hpp"

PYBIND11_MODULE(vectors, m) {
    m.doc() = "Add integer vectors or compute their dot product.";
    m.def("dot", [](std::vector<std::int64_t> a0, std::vector<std::int64_t> a1) -> std::int64_t {
        return ::vectors::dot(a0, a1);
    }, pybind11::arg("left"), pybind11::arg("right"), pybind11::call_guard<pybind11::gil_scoped_release>());
    m.def("add", [](std::vector<std::int64_t> a0, std::vector<std::int64_t> a1) -> std::vector<std::int64_t> {
        return ::vectors::add(a0, a1);
    }, pybind11::arg("left"), pybind11::arg("right"), pybind11::call_guard<pybind11::gil_scoped_release>());
}
