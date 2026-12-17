#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <utility>
#include <vector>
#include "battle.hpp"

PYBIND11_MODULE(battle, m) {
    m.doc() = "Advance Tidelock with the native simulation.";
    m.def("advance", [](std::vector<std::int64_t> a0, std::vector<std::int64_t> a1, std::int64_t a2) -> std::vector<std::int64_t> {
        return ::battle::advance(a0, a1, a2);
    }, pybind11::arg("frame"), pybind11::arg("orders"), pybind11::arg("steps"), pybind11::call_guard<pybind11::gil_scoped_release>());
}
