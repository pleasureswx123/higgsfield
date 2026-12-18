"""项目所有者的固定业务权限，不包含平台运维、供应商或财务管理。"""
TRASH_MANAGERS = frozenset({'admin', 'owner'})
CREATOR_ACTIONS = frozenset({'asset:remove', 'element:remove', 'element:edit', 'asset:edit', 'content:review'})


def limit_scope(role, code, scope):
    """角色继承、项目自定义授权均不能突破内容操作的角色限制。"""
    if code in {'element:edit', 'asset:edit'} and role in TRASH_MANAGERS:
        return 'project'
    if code in CREATOR_ACTIONS or code in {'folder:write', 'element:copy', 'asset:create', 'element:create', 'asset:upload'}:
        if role not in TRASH_MANAGERS and role != 'producer':
            return 'none'
        if role == 'producer' and code in CREATOR_ACTIONS and scope == 'project':
            return 'own'
    return scope


OWNER_PERMISSIONS = frozenset("""project:read project:edit project:manage project:archive member:read member:manage
asset:read asset:upload asset:create asset:edit asset:reference asset:remove asset:download folder:write
 element:read element:create element:edit element:remove element:configure element:import element:copy
content:review generation:create generation:read output:archive
comment:read comment:create comment:edit:own comment:moderate""".split())
