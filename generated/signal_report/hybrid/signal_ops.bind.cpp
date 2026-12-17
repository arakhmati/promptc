#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <cstdint>
#include <map>
#include <optional>
#include <string>
#include <utility>
#include <vector>
#include "signal_ops.hpp"

PYBIND11_MODULE(signal_ops, m) {
    m.doc() = "Measure a single channel of signed 16-bit PCM audio.";
    pybind11::class_<::signal_ops::Metrics>(m, "Metrics")
        .def(pybind11::init<std::int64_t, std::int64_t, std::int64_t, std::int64_t>(), pybind11::arg("minimum"), pybind11::arg("maximum"), pybind11::arg("variation"), pybind11::arg("energy"))
        .def_readwrite("minimum", &::signal_ops::Metrics::minimum)
        .def_readwrite("maximum", &::signal_ops::Metrics::maximum)
        .def_readwrite("variation", &::signal_ops::Metrics::variation)
        .def_readwrite("energy", &::signal_ops::Metrics::energy);
    m.def("analyze", [](std::vector<std::int64_t> a0) -> ::signal_ops::Metrics {
        return ::signal_ops::analyze(a0);
    }, pybind11::arg("samples"), pybind11::call_guard<pybind11::gil_scoped_release>());
}
