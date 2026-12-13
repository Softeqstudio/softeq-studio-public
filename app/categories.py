"""Helpers for the nested portfolio category tree."""
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set

from .models import Category


@dataclass
class Node:
    category: Category
    depth: int = 0
    children: List["Node"] = field(default_factory=list)


def build_tree(categories: Iterable[Category]) -> List[Node]:
    """Build a tree from a flat list, keeping each sibling group in sort order.

    A category whose parent is missing from the list is treated as a root, so
    hiding a parent never makes its children vanish from admin views."""
    cats = sorted(categories, key=lambda c: (c.sort_order, c.id))
    nodes: Dict[int, Node] = {c.id: Node(c) for c in cats}
    roots: List[Node] = []
    for cat in cats:
        node = nodes[cat.id]
        parent = nodes.get(cat.parent_id) if cat.parent_id else None
        if parent is not None and parent is not node:
            parent.children.append(node)
        else:
            roots.append(node)

    def set_depth(items: List[Node], depth: int, seen: Set[int]) -> None:
        for n in items:
            if n.category.id in seen:
                continue
            seen.add(n.category.id)
            n.depth = depth
            set_depth(n.children, depth + 1, seen)

    set_depth(roots, 0, set())
    return roots


def flatten(nodes: List[Node]) -> List[Node]:
    out: List[Node] = []
    for n in nodes:
        out.append(n)
        out.extend(flatten(n.children))
    return out


def descendant_ids(categories: Iterable[Category], root_id: int) -> Set[int]:
    """The id of `root_id` plus every category nested under it."""
    by_parent: Dict[Optional[int], List[int]] = {}
    for c in categories:
        by_parent.setdefault(c.parent_id, []).append(c.id)
    result: Set[int] = set()
    stack = [root_id]
    while stack:
        current = stack.pop()
        if current in result:
            continue
        result.add(current)
        stack.extend(by_parent.get(current, []))
    return result


def only_published(categories: Iterable[Category]) -> List[Category]:
    return [c for c in categories if c.is_published]
