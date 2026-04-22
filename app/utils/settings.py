from app.models import Setting
from app.extensions import db


def get_setting(key: str, default=None):
    setting = Setting.query.filter_by(key=key).first()
    return setting.value if setting else default


# for updating setting values
def set_setting(key: str, value: str):
    setting = Setting.query.filter_by(key=key).first()

    if setting:
        setting.value = value
    else:
        setting = Setting(key=key, value=value)
        db.session.add(setting)

    db.session.commit()


#helper functions

def get_bool_setting(key: str, default=False):
    value = get_setting(key, str(default).lower())
    return str(value).lower() == "true"

def get_int_setting(key: str, default=0):
    try:
        return int(get_setting(key, default))
    except:
        return default