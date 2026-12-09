"""Configure local demo password interactively; never print or persist plaintext."""
from getpass import getpass
import json
from storage import Store, password_record

if __name__ == '__main__':
    store=Store(); store.initialize()
    password=getpass('Новый пароль (не менее 12 символов): ')
    if len(password)<12 or password!=getpass('Повторите пароль: '):
        raise SystemExit('Пароли не совпадают или слишком короткие')
    (store.directory/'credentials.json').write_text(json.dumps(password_record(password)),encoding='utf-8')
    with store.connect() as db: db.execute('DELETE FROM sessions')
    print('Пароль настроен. Старые сессии закрыты.')
