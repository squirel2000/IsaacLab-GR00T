import json
import yaml

# The C parser reads the documents about ten times faster; every page load reads them several times.
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def safe_load(text):
    return yaml.load(text, Loader=LOADER)

def get_at(data, path: list):
    for key in path:
        data = data[key]
    return data

def scalar_node(node, path: list):
    for key in path:
        if isinstance(node, yaml.MappingNode):
            node = next(v for k, v in node.value if safe_load(yaml.serialize(k)) == key)
        elif isinstance(node, yaml.SequenceNode) and type(key) is int and key >= 0:
            node = node.value[key]
        else:
            raise ValueError("Invalid field path")
    return node

def separate_tree(value):
    if isinstance(value, dict):
        return {k: separate_tree(v) for k, v in value.items()}
    if isinstance(value, list):
        return [separate_tree(v) for v in value]
    return value

def same_tree(left, right) -> bool:
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(same_tree(left[k], right[k]) for k in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(same_tree(a,b) for a,b in zip(left,right))
    return left == right

def edit_field(text: str, path: list, value) -> str:
    if type(value) not in (str, int, float, bool, type(None)):
        raise ValueError("New value must be a scalar")
    try:
        node = scalar_node(yaml.compose(text), path)
        if not isinstance(node, yaml.ScalarNode):
            raise ValueError("Field must be a scalar")
        start, end = node.start_mark.index, node.end_mark.index
        if text[start:start + 1] in ("&", "!"):
            raise ValueError("Field edits on anchored or tagged scalars are unsupported")
        rendered = json.dumps(value, ensure_ascii=False, allow_nan=False)
        if type(value) is float and "e" in rendered and "." not in rendered:
            rendered = rendered.replace("e", ".0e")
        if node.style in ("|", ">") and text[start:end].endswith("\n"):
            rendered += "\r\n" if text[start:end].endswith("\r\n") else "\n"
        result = text[:start] + rendered + text[end:]
        expected = separate_tree(safe_load(text))
        if path:
            get_at(expected, path[:-1])[path[-1]] = value
        else:
            expected = value
        actual = safe_load(result)
        if not same_tree(actual, expected):
            raise ValueError("Edit changes other values or cannot represent scalar")
        return result
    except (yaml.YAMLError, KeyError, IndexError, TypeError, StopIteration, RecursionError) as exc:
        raise ValueError("Invalid scalar edit") from exc

def replace_field(text: str, path: list, value) -> str:
    """Replace a whole field, preserving the rest of the document bytes."""
    try:
        node = scalar_node(yaml.compose(text), path)
        start, end = node.start_mark.index, node.end_mark.index
        rendered = json.dumps(value, ensure_ascii=False, allow_nan=False)
        # A block mapping occupies whole lines; keep its leading indentation
        # and preserve the separator before the next sibling.
        if isinstance(node, (yaml.MappingNode, yaml.SequenceNode)) and not node.flow_style:
            rendered += "\n" + " " * node.end_mark.column
        result = text[:start] + rendered + text[end:]
        expected = separate_tree(safe_load(text))
        get_at(expected, path[:-1])[path[-1]] = value
        if not same_tree(safe_load(result), expected):
            raise ValueError("Edit changes other values or cannot represent field")
        return result
    except (yaml.YAMLError, KeyError, IndexError, TypeError, StopIteration, RecursionError) as exc:
        raise ValueError("Invalid field edit") from exc


def comment_help(text: str) -> dict:
    result = {}
    lines = text.splitlines()
    def walk(node, path):
        if isinstance(node, yaml.MappingNode):
            for key, value in node.value:
                current = path + [key.value]
                line = key.start_mark.line
                # Scanner marks include quoted and plain scalar contents, including hashes.
                end = value.end_mark
                if end.line == line:
                    suffix = lines[line][end.column:]
                else:
                    suffix = lines[line][key.end_mark.column:].lstrip()
                    suffix = suffix.removeprefix(":")
                comment = suffix.partition("#")[2].strip() if suffix.lstrip().startswith("#") else ""
                if not comment and line and lines[line-1].lstrip().startswith("#"):
                    comment = lines[line-1].strip()[1:].strip()
                if comment:
                    result[json.dumps(current, separators=(",", ":"))] = comment
                walk(value, current)
        elif isinstance(node, yaml.SequenceNode):
            for index, value in enumerate(node.value):
                walk(value, path + [index])
    walk(yaml.compose(text), [])
    return result


def verified(result, expected):
    """The edited text, or ValueError when it does not hold exactly the expected data."""
    try:
        ok = same_tree(safe_load(result), separate_tree(expected))
    except yaml.YAMLError as exc:
        raise ValueError("Edit cannot represent the new value") from exc
    if not ok:
        raise ValueError("Edit changes other values")
    return result


def move_answered(text, index, answer):
    """Take one entry out of open_questions and record it with its answer."""
    expected=separate_tree(safe_load(text))
    entry=dict(question=expected["open_questions"].pop(index),answer=answer)
    if not isinstance(expected.get("answered_questions") or [],list):
        raise ValueError("answered_questions must be a list")
    known="answered_questions" in expected
    expected["answered_questions"]=[*(expected.get("answered_questions") or []),entry]
    questions=scalar_node(yaml.compose(text),["open_questions"])
    if questions.flow_style:
        result=replace_field(text,["open_questions"],expected["open_questions"])
    else:
        # Only the lines of the answered entry go; comments around it stay.
        node=questions.value[index]
        start=text.rfind("\n",0,node.start_mark.index)+1
        end=line_end(text,content_end(text,node))
        result=text[:start]+text[end:].removeprefix("\n")
        if not expected["open_questions"]:
            key=next(k for k,_ in yaml.compose(text).value if k.value=="open_questions")
            colon=text.index(":",key.end_mark.index)+1
            result=result[:colon]+" []"+result[colon:]
    if known:
        node=scalar_node(yaml.compose(result),["answered_questions"])
        rows=card_dump([entry])
        if isinstance(node,yaml.SequenceNode) and node.value and not node.flow_style:
            end=line_end(result,content_end(result,node))
            indent="\n"+" "*node.start_mark.column
            result=result[:end]+indent+rows.replace("\n",indent)+result[end:]
        elif isinstance(node,yaml.SequenceNode) and node.value:
            result=replace_field(result,["answered_questions"],expected["answered_questions"])
        else:
            result=result[:node.start_mark.index].rstrip(" ")+"\n"+rows+result[node.end_mark.index:]
    else:
        result=result.rstrip("\n")+"\n\n"+card_dump(dict(answered_questions=[entry]))+"\n"
    return verified(result,expected)


class CardDumper(yaml.SafeDumper):
    """Render card evidence and source entries using the existing flow style."""


def card_mapping(dumper, value):
    flow = "src" in value or "kind" in value or "signal" in value
    node = dumper.represent_mapping("tag:yaml.org,2002:map", value, flow_style=flow)
    for key, child in node.value:
        if key.value in ("v", "ev", "path") and isinstance(child, yaml.ScalarNode) and child.tag.endswith(":str"):
            child.style = '"'
    return node


CardDumper.add_representer(dict, card_mapping)


class FlowDumper(CardDumper):
    """The same, on one line: a block mapping cannot stand in a flow collection."""


def flow_mapping(dumper, value):
    node = card_mapping(dumper, value)
    node.flow_style = True
    return node


FlowDumper.add_representer(dict, flow_mapping)


def card_dump(value, flow=False):
    return yaml.dump(value, Dumper=FlowDumper if flow else CardDumper, allow_unicode=True, sort_keys=False,
                     width=100000, default_flow_style=flow).rstrip("\n")


def content_end(text, node):
    """The index after the last content character; a block's own end mark lies on the next entry."""
    while isinstance(node,(yaml.SequenceNode,yaml.MappingNode)) and not node.flow_style and node.value:
        node=node.value[-1][1] if isinstance(node,yaml.MappingNode) else node.value[-1]
    end=node.end_mark.index
    if isinstance(node,yaml.ScalarNode) and node.style in ("|",">"):
        end=len(text[:end].rstrip())
    return end


def line_end(text, index):
    end=text.find("\n",index)
    return len(text) if end<0 else end


def with_value(text, path, value):
    """The document's data with one field set."""
    if not path:
        return value
    data=separate_tree(safe_load(text))
    get_at(data,path[:-1])[path[-1]]=value
    return data


def card_replace(text, path, value):
    node = scalar_node(yaml.compose(text), path)
    if isinstance(node, (yaml.SequenceNode, yaml.MappingNode)) and not node.flow_style:
        end = content_end(text,node)
        rendered = card_dump(value).replace("\n", "\n"+" "*node.start_mark.column)
    else:
        end = node.end_mark.index
        rendered = card_dump(value, flow=True)
        if rendered.endswith("\n..."):
            rendered = rendered[:-4]
        if isinstance(node,yaml.ScalarNode) and node.style in ("|",">"):
            end = content_end(text,node)
    return verified(text[:node.start_mark.index]+rendered+text[end:], with_value(text,path,value))


def card_add(text, path, key, value):
    node = scalar_node(yaml.compose(text), path)
    fields = get_at(safe_load(text), path)
    if key in fields:
        return card_replace(text, path+[key], value)
    if node.flow_style:
        return card_replace(text, path, {**fields, key: value})
    indent = " "*node.start_mark.column
    rendered = card_dump({key:value}).replace("\n", "\n"+indent)
    # After the last field, and after a comment on its line.
    end = line_end(text, content_end(text,node))
    return verified(text[:end]+"\n"+indent+rendered+text[end:], with_value(text,path+[key],value))


def card_sequence(text, path, values, keep, last=False):
    """Replace selected sequence entries while retaining original lines for others."""
    node = scalar_node(yaml.compose(text), path)
    old = get_at(safe_load(text), path)
    stay = [v for v in old or [] if keep(v)]
    rows = stay+values if last else values+stay
    if not old or not rows or node.flow_style:
        return card_replace(text,path,rows)
    def lines(entry):
        start = text.rfind("\n",0,entry.start_mark.index)+1
        return text[start:line_end(text,content_end(text,entry))]
    kept = [lines(child) for i, child in enumerate(node.value) if keep(old[i])]
    indent = " "*node.start_mark.column
    new = [indent+card_dump(values).replace("\n","\n"+indent)] if values else []
    start = text.rfind("\n",0,node.start_mark.index)+1
    end = line_end(text,content_end(text,node))
    result = text[:start]+"\n".join(kept+new if last else new+kept)+text[end:]
    return verified(result, with_value(text,path,rows))
