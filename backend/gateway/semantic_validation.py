"""Bounded YAML parsing; structural validation only, not runtime schema approval."""
import yaml

def validate_semantic(text):
    try:
        if len(text)>200000 or any(isinstance(t,(yaml.tokens.AliasToken,yaml.tokens.AnchorToken,yaml.tokens.TagToken)) for t in yaml.scan(text)):
            raise ValueError('YAML aliases, anchors and explicit tags are not supported')
        obj=yaml.safe_load(text)
    except (yaml.YAMLError, RecursionError):
        raise ValueError('invalid semantic YAML') from None
    if not isinstance(obj,dict) or not obj:
        raise ValueError('semantic YAML must be a nonempty mapping')
    return obj
