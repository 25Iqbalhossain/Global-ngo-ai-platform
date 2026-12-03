"""Small deterministic SQL compiler for explicitly approved single-table reporting.
No model-generated SQL, joins, arbitrary expressions or literals are accepted.
"""
import re

SENSITIVE = re.compile(r'password|secret|token|email|phone|nid|passport|address|birth|salary|national.?id', re.I)

def compile_report(dialect, policy, plan, cap, database_name=None):
    if not isinstance(plan, dict) or set(plan) != {'table','operation','column','group_by'}:
        raise ValueError('Invalid report plan')
    table, op, col, group = (plan[k] for k in ('table','operation','column','group_by'))
    if not all(isinstance(x,str) for x in (table,op,col,group)) or table not in policy or op not in ('list','count','sum','avg','min','max'):
        raise ValueError('Invalid table or operation')
    allowed = policy[table]
    if not allowed or any(x and (x not in allowed or SENSITIVE.search(x)) for x in (col,group)):
        raise ValueError('Column not approved')
    quote = '`' if dialect=='mysql' else '"'
    def q(x): return quote+x.replace(quote,quote*2)+quote
    if op=='list':
        if not col or group: raise ValueError('List requires one column')
        fields=q(col)
    else:
        if op!='count' and not col: raise ValueError('Metric requires a column')
        # COUNT(column) rather than COUNT(*) maintains SQLite authorizer compatibility.
        if not col: raise ValueError('Count requires an approved non-null identifier')
        fields=(q(group)+' AS group_value, ' if group else '')+op.upper()+'('+q(col)+') AS metric_value'
    source = ('"public".' if dialect=='postgres' else (q(database_name)+'.' if dialect=='mysql' and database_name else ''))+q(table)
    return 'SELECT '+fields+' FROM '+source+(' GROUP BY '+q(group) if group else '')+' LIMIT '+str(max(1,min(500,int(cap))))
