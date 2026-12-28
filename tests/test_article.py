"""Mock UIA trees executing the production overlay; no native NVDA APIs."""
import ast
import pathlib
import unittest

SOURCE = pathlib.Path(__file__).resolve().parents[1] / 'unigramPlusTiflocompMod/appModules/unigram.py'
class Role:
    LIST = 'list'
    LISTITEM = 'listitem'
    TABCONTROL = 'tab'
    STATICTEXT = 'text'
    GROUPING = 'group'
    BUTTON = 'button'
class Node:
    def __init__(self, name='', role=Role.GROUPING, aid='', children=()):
        self.name, self.role, self.UIAAutomationId = name, role, aid
        self.children = list(children)
        self.parent = None
        for c in self.children: c.parent = self
    @property
    def next(self):
        if self.parent is None: return None
        siblings = self.parent.children
        index = siblings.index(self) + 1
        return siblings[index] if index < len(siblings) else None
    @property
    def previous(self):
        if self.parent is None: return None
        siblings = self.parent.children
        index = siblings.index(self)
        return siblings[index - 1] if index else None
    @property
    def childCount(self): return len(self.children)
    @property
    def firstChild(self): return self.children[0] if self.children else None
    @property
    def lastChild(self): return self.children[-1] if self.children else None
class ListItem(Node):
    def _get_name(self): return self.name

def UIAid(obj, *ids):
    return obj is not None and obj.UIAAutomationId in ids

parsed = ast.parse(SOURCE.read_text(encoding='utf-8-sig'))
classes = [x for x in parsed.body if isinstance(x, ast.ClassDef) and x.name == 'EmptyNameOfListItem']
helpers = [x for x in parsed.body if isinstance(x, ast.FunctionDef) and x.name == 'getInstantViewList']
ns = dict(ListItem=ListItem, UIAid=UIAid, Role=Role)
exec(compile(ast.Module(body=helpers, type_ignores=[]), str(SOURCE), 'exec'), ns)
exec(compile(ast.Module(body=classes, type_ignores=[]), str(SOURCE), 'exec'), ns)
Overlay = ns['EmptyNameOfListItem']

def article(children, wrapped=True):
    row = Overlay(children=children, role=Role.LISTITEM)
    host = Node(role=Role.LIST, aid='ScrollingHost', children=[row])
    tabs = Node(aid='TabListView')
    Node(role=Role.TABCONTROL, aid='Navigation', children=[tabs, Node(children=[host]) if wrapped else host])
    return row

class Tests(unittest.TestCase):
    def test_disappearing_descendant_preserves_native_fallback(self):
        class Gone(Node):
            @property
            def next(self): raise RuntimeError('Object no longer available')
        self.assertEqual(article([Gone('Text', Role.STATICTEXT)])._get_name(), '')

    def test_descendant_walk_is_bounded(self):
        row = article([Node(str(i), Role.STATICTEXT) for i in range(200)])
        self.assertEqual(row._get_name().splitlines(), [str(i) for i in range(128)])

    def test_navigation_ancestry_is_bounded(self):
        row = Overlay(role=Role.LISTITEM, children=[Node('Text', Role.STATICTEXT)])
        node = Node(role=Role.LIST, aid='ScrollingHost', children=[row])
        for unused in range(6):
            node = Node(children=[node])
        Node(role=Role.TABCONTROL, aid='Navigation', children=[node])
        self.assertEqual(row._get_name(), '')

    def test_named_button_label_preserved(self):
        self.assertEqual(article([Node('Caption', Role.BUTTON)], False)._get_name(), 'Caption')
    def test_wide_subtree_not_materialized(self):
        class LazyGroup(Node):
            def __init__(self):
                self.name, self.role, self.UIAAutomationId, self.parent = '', Role.GROUPING, '', None
            @property
            def children(self): raise RuntimeError('Must not enumerate a wide subtree')
            @children.setter
            def children(self, value): pass
            @property
            def firstChild(self): return Node('Body', Role.STATICTEXT)
        row = article([LazyGroup()])
        self.assertEqual(row._get_name(), 'Body')
    def test_current_native_article_wrapper(self):
        row = article([Node('Example paragraph', Role.STATICTEXT)])
        self.assertEqual(row._get_name(), 'Example paragraph')
    def test_legacy_layout(self):
        self.assertEqual(article([Node('Legacy', Role.STATICTEXT)], False)._get_name(), 'Legacy')
    def test_outside_article_preserves_native(self):
        row = Overlay('Native name', role=Role.LISTITEM, children=[Node('Other text', Role.STATICTEXT)])
        Node(aid='ScrollingHost', children=[row])
        self.assertEqual(row._get_name(), 'Native name')
    def test_nested_list_collects_all_text(self):
        row = article([Node(children=[Node('First item', Role.STATICTEXT), Node('Second item', Role.STATICTEXT)])])
        self.assertEqual(row._get_name(), 'First item\nSecond item')
    def test_link_inside_rich_text_not_repeated(self):
        row = article([Node('Text with link', Role.STATICTEXT, children=[Node('link', 'link')])])
        self.assertEqual(row._get_name(), 'Text with link')
    def test_empty_row_returns_empty_string(self):
        self.assertEqual(article([])._get_name(), '')
    def test_same_id_without_navigation_not_article(self):
        row = Overlay('native', role=Role.LISTITEM, children=[Node('private', Role.STATICTEXT)])
        Node(children=[Node(aid='ScrollingHost', children=[row])])
        self.assertEqual(row._get_name(), 'native')
    def test_existing_name_retained(self):
        row = article([Node('child', Role.STATICTEXT)])
        row.name = 'existing'
        self.assertEqual(row._get_name(), 'existing')
    def test_named_wrapper_does_not_hide_nested_text(self):
        row = article([Node('container', children=[Node('body', Role.STATICTEXT)])])
        self.assertEqual(row._get_name(), 'body')

if __name__ == '__main__': unittest.main(verbosity=2)