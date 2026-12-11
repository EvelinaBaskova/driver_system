from utils.db_manager import init_db
from ui.auth_window import AuthApp

if __name__ == "__main__":
    init_db()
    app = AuthApp()
    app.mainloop()