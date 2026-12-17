"""The prompt's declarations define the native API, even if helpers are linkable."""

import unittest

from promptc_native_api import check_native


LIBRARY = {
    "module": "library",
    "functions": {"scale": {}},
    "structs": {"Point": {}},
    "types": {"Buffer": {}},
    "variables": {"COUNT": {"type": "integer"}},
    "constants": {"LIMIT": {"type": "integer", "value": 5}},
}


class NativeAccessTests(unittest.TestCase):
    def check(self, code, target="Rust", deps=None):
        if deps is None:
            deps = {"geometry": LIBRARY}
        check_native(code.encode(), {}, deps, target, "client")

    def test_direct_access_and_imports(self):
        self.check("""
            use crate::{geometry::{Point, Buffer as B, scale}, std::io};
            use geometry::{self as geo, LIMIT};
            fn main() { let _ = geo::scale(2); let _ = geometry::COUNT; }
        """)
        self.check("""
            namespace geo = ::geometry;
            using geo::Point;
            using Storage = geometry::Buffer;
            auto x = geo::scale(geometry::LIMIT);
            void reset() { ::geo::COUNT = 0; }
        """, "C++")

    def test_reject_undeclared_qualified_access(self):
        for target in ("Rust", "C++"):
            for path in ("geometry::helper", "geometry::_cache", "geometry :: detail :: compute",
                         "geometry /* note */ :: secret", "geometry::Point::detail::internal"):
                with self.subTest(target=target, path=path):
                    with self.assertRaisesRegex(ValueError, "client: geometry::.*private"):
                        self.check(f"{path}();", target)

    def test_rust_groups_and_aliases(self):
        for source in (
            "use geometry::{Point, helper as f};",
            "pub use crate::{geometry::{scale, helper}, std::io};",
            "use geometry::{self as geo, Point}; geo::helper();",
            "use crate::geometry as geo; use geo as g; g::helper();",
            "use ::geometry::{Point, helper};",
            "use geometry::r#helper;",
            "super::super::geometry::helper();",
            "extern crate geometry as geo; geo::helper();",
        ):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "geometry::helper"):
                self.check(source)

    def test_cpp_namespace_aliases(self):
        for source in (
            "namespace geo = geometry; using geo::helper;",
            "namespace a = ::geometry; namespace b = a; b :: helper();",
            "int f() { return ::geometry::helper(); }",
            "namespace local = geometry::detail; local::compute();",
        ):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "geometry::"):
                self.check(source, "C++")

    def test_wildcards_only_rejected_for_prompt_dependencies(self):
        self.check("use std::io::*; use crate::local::*;")
        self.check("using namespace std;", "C++")
        for target, source in (
            ("Rust", "use geometry::*;"),
            ("Rust", "use crate::{geometry::{Point,*}};"),
            ("C++", "using namespace ::geometry;"),
            ("C++", "namespace g = geometry; using namespace g;"),
        ):
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "explicitly"):
                self.check(source, target)

    def test_comments_literals_and_local_helpers(self):
        self.check('''
            // use geometry::helper;
            fn helper<'a>(s: &'a str) {}
            let example = r##"say "geometry::helper" here"##;
            let _ = local::detail::helper();
        ''')
        self.check(r'''
            /* geometry::detail::helper() */
            auto example = R"msg("geometry::helper")msg";
            auto s = "\"geometry::helper\"";
            namespace local { int helper() { return 42; } }
            int f() { return local::helper(); }
        ''', "C++")

    def test_facade_exports(self):
        deps = {"stl": {"exports": ["Queue"]}}
        self.check("use stl::Queue; stl::Queue::<i64>::new();", "Rust", deps)
        self.check("using promptc::Queue; promptc::Queue<int> q;", "C++", deps)
        for target, path in (("Rust", "stl::queue::Queue"), ("C++", "promptc::Node")):
            with self.assertRaisesRegex(ValueError, "private"):
                self.check(path, target, deps)


class LibraryInterfaceTests(unittest.TestCase):
    def test_public_declarations_and_local_helpers(self):
        check_native(b"""
            pub struct Point(pub i64);
            pub struct Buffer<T>(Vec<T>);
            pub static mut COUNT: usize = 0;
            pub const LIMIT: usize = 5;
            fn helper(x: i64) -> i64 { x }
            pub fn scale(x: i64) -> i64 { helper(x) }
        """, LIBRARY, {}, "Rust", "geometry.rs")
        check_native(b"""
            namespace geometry {
            struct Point { int x; };
            template<typename T> class Buffer {};
            inline int COUNT = 0;
            constexpr int LIMIT = 5;
            namespace detail { int helper(int x) { return x; } }
            inline int scale(int x) { return detail::helper(x); }
            }
        """, LIBRARY, {}, "C++", "geometry.hpp")

    def test_missing_declarations(self):
        for group in ("functions", "types", "structs", "variables", "constants"):
            for target in ("Rust", "C++"):
                with self.subTest(group=group, target=target):
                    tree = {"module": "library", group: {"absent": {}}}
                    with self.assertRaisesRegex(ValueError, "missing public .* absent"):
                        check_native(b"// absent", tree, {}, target, "empty")

    def test_private_definitions_or_calls_do_not_satisfy_a_library_function(self):
        for target, source in (
            ("Rust", "fn scale() {}"),
            ("Rust", "impl Point { pub fn scale() {} }"),
            ("C++", "namespace detail { int scale() { return 1; } }"),
            ("C++", "int helper() { return scale(); }"),
        ):
            tree = {"module": "library", "functions": {"scale": {}}}
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "function scale"):
                check_native(source.encode(), tree, {}, target, "geometry")


if __name__ == "__main__":
    unittest.main()
