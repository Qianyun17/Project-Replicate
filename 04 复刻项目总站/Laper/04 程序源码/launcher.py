"""Open the local studio using the OS browser preference."""
import webbrowser

def open_chrome(url):
    try:
        return webbrowser.open_new_tab(url)
    except webbrowser.Error:
        return False
