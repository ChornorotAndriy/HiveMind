# Starts HiveMind and shows any startup errors.
# Запускает HiveMind и сообщает об ошибках запуска.
from modules.catalog import CatalogError


if __name__ == "__main__":
    try:
        from modules.app import run
    except CatalogError as error:
        from PySide6.QtWidgets import QApplication, QMessageBox

        app = QApplication([])
        QMessageBox.critical(None, "Cannot load HiveMind catalog", str(error))
        raise SystemExit(1)
    run()
