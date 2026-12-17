#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <utility>
#include <vector>
#include "wildfire.hpp"

PYBIND11_MODULE(wildfire, m) {
    m.doc() = "Forecast one turn of fire spread on a rectangular map.";
    m.def("forecast", [](std::vector<std::vector<std::int32_t>> a0, std::int64_t a1) -> std::vector<std::vector<std::int32_t>> {
        return ::wildfire::forecast(a0, a1);
    }, pybind11::arg("heat"), pybind11::arg("wind"), pybind11::call_guard<pybind11::gil_scoped_release>());
}
