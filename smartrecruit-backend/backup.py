from storage import Store
if __name__ == '__main__':
    store=Store()
    if not store.path.exists(): raise SystemExit('База ещё не создана')
    print(store.backup())
