"""CategoryRegistry lazy/eager behavior."""

from blender_mcp_suite.registry import Category, CategoryRegistry


def _category(name, calls):
    return Category(
        name=name,
        description=f"{name} tools",
        tool_names=[f"{name}_tool"],
        register=lambda mcp, conn: calls.append(name),
    )


def test_enable_registers_once():
    calls = []
    registry = CategoryRegistry()
    registry.add(_category("materials", calls))
    newly, unknown = registry.enable(["materials"], mcp=None, conn=None)
    assert newly == ["materials"] and unknown == []
    newly, unknown = registry.enable(["materials"], mcp=None, conn=None)
    assert newly == []  # already enabled — no duplicate registration
    assert calls == ["materials"]


def test_unknown_category_reported():
    registry = CategoryRegistry()
    newly, unknown = registry.enable(["nope"], mcp=None, conn=None)
    assert newly == [] and unknown == ["nope"]


def test_enable_all_and_describe():
    calls = []
    registry = CategoryRegistry()
    registry.add(_category("a", calls))
    registry.add(_category("b", calls))
    enabled = registry.enable_all(mcp=None, conn=None)
    assert sorted(enabled) == ["a", "b"]
    described = registry.describe()
    assert all(c["enabled"] for c in described)
    assert described[0]["tools"] == ["a_tool"]


def test_real_categories_have_unique_tools():
    from blender_mcp_suite.tools import all_categories

    categories = all_categories()
    assert len(categories) == 13
    all_tools = [t for c in categories for t in c.tool_names]
    assert len(all_tools) == len(set(all_tools)) == 58
