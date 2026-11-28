"""Role groups and permission checks of wger 1.9.

Basis: app/wger/core/fixtures/groups.json (the permissions of each group),
app/wger/gym/helpers.py (is_any_gym_admin, get_permission_list),
app/wger/gym/views/gym.py#gym_permissions_user_edit, Django's has_perm
(active superusers hold every permission, inactive accounts none).
"""

_CRUD = ('add', 'change', 'delete')


def _crud(app, model):
    return {'{0}.{1}_{2}'.format(app, a, model) for a in _CRUD}


GROUP_PERMISSIONS = {
    'admin': (_crud('config', 'gymconfig') | _crud('config', 'languageconfig') |
              _crud('core', 'language') | _crud('core', 'license') |
              _crud('core', 'repetitionunit') | _crud('core', 'weightunit') |
              _crud('exercises', 'equipment') | _crud('exercises', 'exercise') |
              _crud('exercises', 'exercisecategory') | _crud('exercises', 'exercisecomment') |
              _crud('exercises', 'exerciseimage') | _crud('exercises', 'muscle') |
              _crud('gym', 'gym') | {'gym.gym_trainer', 'gym.manage_gym', 'gym.manage_gyms',
                                      'gym.change_gymadminconfig', 'gym.change_gymconfig',
                                      'gym.change_gymuserconfig'} |
              _crud('nutrition', 'ingredient') | _crud('nutrition', 'ingredientweightunit') |
              _crud('nutrition', 'weightunit')),
    'general_gym_manager': {'config.change_gymconfig', 'gym.add_gym', 'gym.change_gym',
                            'gym.delete_gym', 'gym.manage_gyms', 'gym.change_gymadminconfig'},
    'gym_manager': ({'email.add_log', 'email.change_log'} | _crud('gym', 'contract') |
                    _crud('gym', 'contractoption') | _crud('gym', 'contracttype') |
                    {'gym.change_gym', 'gym.manage_gym', 'gym.change_gymadminconfig',
                     'gym.change_gymconfig'}),
    'gym_trainer': (_crud('gym', 'adminusernote') | _crud('gym', 'userdocument') |
                    {'gym.gym_trainer', 'gym.change_gymadminconfig',
                     'gym.change_gymuserconfig'}),
    'gym_member': set(),
    'exercises_editor': (_crud('exercises', 'equipment') | _crud('exercises', 'exercise') |
                         _crud('exercises', 'exercisecategory') |
                         _crud('exercises', 'exercisecomment') |
                         _crud('exercises', 'exerciseimage') | _crud('exercises', 'muscle')),
}

ROLE_GROUPS = {'user': 'gym_member', 'trainer': 'gym_trainer',
               'admin': 'gym_manager', 'manager': 'general_gym_manager'}


def has_perm(group_names, perm, is_superuser=False, is_active=True):
    """Whether an account holds a permission such as 'gym.manage_gym'.

    group_names: names of the account's wger.auth_group rows (through
    auth_user_groups); is_superuser, is_active: auth_user columns.
    Returns True/False. Called by the app and SQL (Access checks).
    """
    if not is_active:
        return False
    if is_superuser:
        return True
    return any(perm in GROUP_PERMISSIONS.get(g, set()) for g in group_names)


def is_any_gym_admin(group_names, is_superuser=False, is_active=True):
    """True when the account holds gym.manage_gym, gym.manage_gyms or
    gym.gym_trainer. Such accounts are not "members": they are left out of the
    member list, the inactive-member mail and mass mail and get a
    gym_gymadminconfig instead of a gym_gymuserconfig row.
    Basis: wger/gym/helpers.py#is_any_gym_admin. Called by the app and SQL."""
    return any(has_perm(group_names, p, is_superuser, is_active)
               for p in ('gym.manage_gym', 'gym.manage_gyms', 'gym.gym_trainer'))


def grantable_roles(group_names, is_superuser=False, is_active=True):
    """Roles an account may give when adding a member or editing roles.

    Returns a list among 'user', 'trainer', 'admin', 'manager': always 'user'
    and 'trainer'; 'admin' with gym.manage_gym or gym.manage_gyms; 'manager'
    with gym.manage_gyms. Basis: wger/gym/helpers.py#get_permission_list and
    GymUserPermissionForm. Called by the app.
    """
    roles = ['user', 'trainer']
    if has_perm(group_names, 'gym.manage_gym', is_superuser, is_active) or \
            has_perm(group_names, 'gym.manage_gyms', is_superuser, is_active):
        roles.append('admin')
    if has_perm(group_names, 'gym.manage_gyms', is_superuser, is_active):
        roles.append('manager')
    return roles


def role_groups(roles):
    """Group names for chosen roles ('user' -> 'gym_member', 'trainer' ->
    'gym_trainer', 'admin' -> 'gym_manager', 'manager' ->
    'general_gym_manager'). Basis: gym_permissions_user_edit.
    Called by the app (auth_user_groups.C1, C2)."""
    return [ROLE_GROUPS[r] for r in roles if r in ROLE_GROUPS]
