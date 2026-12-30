"""现代 Windows 桌面端浅色主题样式表（SRS 3.2）。"""

APP_STYLESHEET = """
QMainWindow {
    background-color: #F4F6F9;
}
QWidget {
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
    font-size: 13px;
    color: #1E293B;
}
#Sidebar {
    background-color: #1E293B;
    border-right: 1px solid #0F172A;
}
#SidebarToggle {
    background-color: transparent;
    border: none;
    border-radius: 6px;
    padding: 2px 8px;
    color: #94A3B8;
    font-size: 16px;
    font-weight: 700;
}
#SidebarToggle:hover {
    background-color: #334155;
    color: #FFFFFF;
}
#Sidebar[collapsed="true"] {
    border-right: 1px solid #0F172A;
}
#Sidebar[collapsed="true"] #SidebarToggle {
    padding: 2px 0;
}
#AppLogoTitle {
    color: #F8FAFC;
    font-size: 17px;
    font-weight: 700;
    padding: 4px 0;
}
#AppLogoSub {
    color: #94A3B8;
    font-size: 11px;
}
QPushButton[nav="true"] {
    text-align: left;
    padding: 11px 16px;
    border: none;
    border-radius: 6px;
    color: #CBD5E1;
    background-color: transparent;
    font-size: 14px;
}
QPushButton[nav="true"]:hover {
    background-color: #334155;
    color: #FFFFFF;
}
QPushButton[nav="true"][active="true"] {
    background-color: #2563EB;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton[nav="true"][collapsed="true"] {
    text-align: center;
    padding: 11px 0;
}
QFrame[card="true"] {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
}
QPushButton[primary="true"] {
    background-color: #2563EB;
    color: #FFFFFF;
    border: none;
    border-radius: 6px;
    padding: 8px 18px;
    font-weight: 600;
}
QPushButton[primary="true"]:hover {
    background-color: #1D4ED8;
}
QPushButton[primary="true"]:disabled {
    background-color: #93C5FD;
}
QPushButton[danger="true"] {
    background-color: #EF4444;
    color: #FFFFFF;
    border: none;
    border-radius: 6px;
    padding: 8px 16px;
    font-weight: 600;
}
QPushButton[danger="true"]:hover {
    background-color: #DC2626;
}
QPushButton {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 7px 14px;
    color: #1E293B;
}
QPushButton:hover {
    background-color: #F8FAFC;
    border-color: #94A3B8;
}
QTableWidget {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    gridline-color: #F1F5F9;
    selection-background-color: #DBEAFE;
    selection-color: #1E3A8A;
}
QHeaderView::section {
    background-color: #F8FAFC;
    color: #334155;
    padding: 7px 8px;
    border: none;
    border-bottom: 1px solid #E2E8F0;
    font-weight: 600;
}
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 5px;
    padding: 5px 8px;
}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus, QSpinBox:focus {
    border-color: #2563EB;
}
QProgressBar {
    border: 1px solid #CBD5E1;
    border-radius: 5px;
    text-align: center;
    background-color: #E2E8F0;
    height: 20px;
}
QProgressBar::chunk {
    background-color: #2563EB;
    border-radius: 4px;
}
"""
