"""Quellenwahl mit nachgebautem X-Server; der echte Bildschirm wird nicht angefasst."""
import os
import unittest
from types import SimpleNamespace
from typing import Any, Optional

from Xlib import X

from clipping.bildschirm import Bildschirm, Flaeche
from clipping.flaeche import Monitor
from clipping.vordergrund import programm_auf, vollbild_vorn


class Fenster:
    def __init__(self, x: int, y: int, b: int, h: int, pid: int = 1, art: str = "NORMAL", sichtbar: bool = True,
                 klasse: Any = None) -> None:
        self.klasse = klasse
        self.masse = (x, y, b, h)
        self.felder = {"_NET_WM_PID": [pid], "_NET_WM_WINDOW_TYPE": [f"_NET_WM_WINDOW_TYPE_{art}"]}
        self.sichtbar = sichtbar
        self.durchklickbar = False
        self.gefragt = 0

    def change_attributes(self, **_: Any) -> None:
        pass

    def get_full_property(self, atom: str, typ: int) -> Any:
        self.gefragt += 1
        wert = self.felder.get(atom)
        return SimpleNamespace(value=wert) if wert else None

    def get_geometry(self) -> Any:
        return SimpleNamespace(x=0, y=0, width=self.masse[2], height=self.masse[3])

    def translate_coords(self, quelle: Any, x: int, y: int) -> Any:
        return SimpleNamespace(x=-self.masse[0], y=-self.masse[1])

    def shape_get_rectangles(self, _art: int) -> Any:
        return SimpleNamespace(rectangles=[] if self.durchklickbar else [1])

    def get_wm_class(self) -> Any:
        return self.klasse

    def get_attributes(self) -> Any:
        return SimpleNamespace(map_state=X.IsViewable if self.sichtbar else X.IsUnmapped)


class Nachbau(Bildschirm):
    def __init__(self, fenster: dict[int, Fenster]) -> None:
        self.fenster, self.vorn = fenster, 0
        self.stapel: list[int] = []  # von unten nach oben; leer bei einem Fenstermanager, der die Liste nicht führt
        self.arbeitsflaeche = 0
        self._zuletzt: Optional[int] = None
        wurzel = SimpleNamespace(get_geometry=lambda: SimpleNamespace(width=1920, height=1080),
                                 get_full_property=lambda a, t: SimpleNamespace(value={"_NET_ACTIVE_WINDOW": [self.vorn], "_NET_CURRENT_DESKTOP": [
                                     self.arbeitsflaeche], "_NET_CLIENT_LIST_STACKING": list(self.stapel)}[a]), change_attributes=lambda **_: None)
        self.ereignisse: list[Any] = []
        self._wurzel = wurzel
        self._d = SimpleNamespace(intern_atom=lambda n: n, has_extension=lambda n: n == "SHAPE",
                                  create_resource_object=lambda art, nr: self.fenster[nr],
                                  pending_events=lambda: len(self.ereignisse), next_event=lambda: self.ereignisse.pop(0))

    def monitore(self) -> list[Monitor]:
        return [Monitor("DP-1", False, Flaeche(0, 0, 1920, 1080)), Monitor("DP-2", True, Flaeche(1920, 0, 2560, 1440))]


class Quelle(unittest.TestCase):
    def setUp(self) -> None:
        self.b = Nachbau({1: Fenster(100, 50, 801, 601), 2: Fenster(0, 0, 500, 400, pid=os.getpid()),
                          3: Fenster(0, 0, 1920, 1080, art="DESKTOP")})

    def test_fenster_und_eigenes_im_vordergrund(self) -> None:
        self.b.vorn = 2
        self.assertIsNone(self.b.quelle("fenster", None))  # noch kein fremdes gesehen
        self.b.vorn = 1
        self.assertEqual(self.b.quelle("fenster", None), Flaeche(100, 50, 800, 600))
        self.b.vorn = 2
        self.assertEqual(self.b.quelle("fenster", None), Flaeche(100, 50, 800, 600))
        self.b.fenster[1].sichtbar = False
        self.assertIsNone(self.b.quelle("fenster", None))

    def test_nie_der_ganze_bildschirm(self) -> None:
        for vorn in (0, 3):
            self.b.vorn = vorn
            self.assertIsNone(self.b.quelle("fenster", None))

    def test_bereich_wird_zugeschnitten(self) -> None:
        self.assertIsNone(self.b.quelle("bereich", [1800, -10, 400, 201]))  # nur 120 breit: zu klein
        self.assertEqual(self.b.quelle("bereich", [1600, -10, 400, 201]), Flaeche(1600, 0, 320, 190))
        self.assertIsNone(self.b.quelle("bereich", None))

    def test_programm_im_vordergrund(self) -> None:
        for klasse, name in ((("roblox", "Roblox"), "Roblox"), (("spiel", ""), "spiel"), (None, ""), (("n", "org.gnome.Nautilus"), ""),
                             (("m", "Minecraft 1.20.1"), "Minecraft 1.20.1"), (("o", "com.obsproject.Studio"), "Studio")):
            self.b.fenster[1].klasse, self.b.vorn = klasse, 1
            self.assertEqual(programm_auf(self.b), name)
        for eigen in (0, 2, 3):  # nichts, Clipsel selbst, Desktop
            if eigen:
                self.b.fenster[eigen].klasse = ("x", "X")
            self.b.vorn = eigen
            self.assertEqual(programm_auf(self.b), "")


class Vollbild(unittest.TestCase):
    def vorn(self, f: Fenster, *zustaende: str) -> Nachbau:
        f.felder["_NET_WM_STATE"] = [f"_NET_WM_STATE_{z}" for z in zustaende]
        b = Nachbau({1: f})
        b.vorn = 1
        return b

    def test_was_zaehlt(self) -> None:
        for x, y, breite, hoehe, zustaende, art, erwartet in (
                (0, 0, 1920, 1080, ["FULLSCREEN"], "NORMAL", True),
                (0, 0, 1920, 1080, [], "NORMAL", True),  # Fenster ohne Rahmen
                (0, 0, 1920, 1079, [], "NORMAL", True),
                (0, 0, 1920, 1080, ["FULLSCREEN", "MAXIMIZED_HORZ", "MAXIMIZED_VERT"], "NORMAL", True),  # Browser, vorher maximiert
                (0, 0, 1920, 1080, ["MAXIMIZED_HORZ", "MAXIMIZED_VERT"], "NORMAL", False),
                (0, 27, 1920, 1053, [], "NORMAL", False),
                (100, 100, 800, 600, ["FULLSCREEN"], "NORMAL", False),  # noch auf dem Weg dahin
                (0, 0, 1920, 1080, [], "DESKTOP", False), (0, 0, 1920, 1080, [], "DOCK", False)):
            with self.subTest(x=x, y=y, breite=breite, hoehe=hoehe, zustaende=zustaende, art=art):
                self.assertIs(self.vorn(Fenster(x, y, breite, hoehe, art=art), *zustaende).vollbild("bildschirm:DP-1", None), erwartet)
        self.assertFalse(self.vorn(Fenster(0, 0, 1920, 1080, pid=os.getpid()), "FULLSCREEN").vollbild("bildschirm:DP-1", None))
        schatten = Fenster(-20, -20, 1960, 1120)
        schatten.felder["_GTK_FRAME_EXTENTS"] = [30, 30, 30, 30]
        self.assertFalse(self.vorn(schatten).vollbild("bildschirm:DP-1", None))
        self.assertFalse(Nachbau({}).vollbild("bildschirm", None))

    def test_auf_welchem_bildschirm(self) -> None:
        b = self.vorn(Fenster(0, 0, 1920, 1080), "FULLSCREEN")
        for art, bereich, erwartet in (("bildschirm", None, False), ("bildschirm:DP-1", None, True), ("bildschirm:DP-2", None, False),
                                       ("bildschirm:weg", None, False), ("fenster", None, True), ("bereich", [100, 100, 400, 300], True),
                                       ("bereich", [2000, 100, 400, 300], False), ("bereich", None, False)):
            with self.subTest(art=art, bereich=bereich):
                self.assertIs(b.vollbild(art, bereich), erwartet)

    def test_bereich_ueber_zwei_bildschirme(self) -> None:
        """Von beiden kommt etwas in den Clip, also muss das Programm auch beide füllen."""
        bereich = [1500, 100, 1000, 300]
        self.assertFalse(self.vorn(Fenster(1920, 0, 2560, 1440), "FULLSCREEN").vollbild("bereich", bereich))
        self.assertFalse(self.vorn(Fenster(0, 0, 1920, 1080), "FULLSCREEN").vollbild("bereich", bereich))
        self.assertTrue(self.vorn(Fenster(0, 0, 4480, 1440)).vollbild("bereich", bereich))

    def test_nicht_mehr_zu_sehen(self) -> None:
        """Manche Fenstermanager nennen ein minimiertes Fenster weiter das aktive."""
        self.assertFalse(self.vorn(Fenster(0, 0, 1920, 1080), "FULLSCREEN", "HIDDEN").vollbild("fenster", None))
        self.assertFalse(self.vorn(Fenster(0, 0, 1920, 1080, sichtbar=False), "FULLSCREEN").vollbild("fenster", None))

    def test_wo_aufgenommen_wird(self) -> None:
        """Aufgenommen wird die Stelle, an der das Fenster lag. Ein Vollbild auf dem anderen Bildschirm ändert daran nichts."""
        b = self.vorn(Fenster(1920, 0, 2560, 1440), "FULLSCREEN")
        self.assertTrue(vollbild_vorn(b, "fenster", None))
        self.assertFalse(vollbild_vorn(b, "fenster", None, Flaeche(100, 50, 800, 600)))
        self.assertTrue(vollbild_vorn(b, "fenster", None, Flaeche(1920, 0, 2560, 1440)))
        groesser = self.vorn(Fenster(-3, -3, 1926, 1086))  # ragt auf den Nachbarn, deckt aber alles, was aufgenommen wird
        self.assertTrue(vollbild_vorn(groesser, "fenster", None, Flaeche(0, 0, 1922, 1080)))

    def uebereinander(self, *fenster: Fenster, vorn: int = 1) -> Nachbau:
        """Von oben nach unten, nummeriert ab 1. Der aufgenommene Bildschirm ist DP-1, daneben liegt DP-2."""
        b = Nachbau(dict(enumerate(fenster, 1)))
        b.vorn, b.stapel = vorn, list(range(len(fenster), 0, -1))
        return b

    def test_fokus_auf_dem_zweiten_bildschirm(self) -> None:
        spiel, desktop = Fenster(0, 0, 1920, 1080), Fenster(0, 0, 4480, 1440, art="DESKTOP")
        spiel.felder["_NET_WM_STATE"] = ["_NET_WM_STATE_FULLSCREEN"]
        chat = Fenster(2000, 100, 900, 700)
        for vorn in (1, 2, 3, 0):
            b = self.uebereinander(chat, spiel, desktop, vorn=vorn)
            self.assertTrue(b.vollbild("bildschirm:DP-1", None), vorn)
            self.assertTrue(b.vollbild("bereich", [100, 100, 400, 300]))
            self.assertFalse(b.vollbild("bildschirm:DP-2", None))
            self.assertFalse(b.vollbild("bereich", [1500, 100, 1000, 300]))  # reicht zum Chat hinüber
            self.assertIs(b.vollbild("fenster", None), vorn == 2)
            self.assertIs(vollbild_vorn(b, "fenster", None, Flaeche(0, 0, 1920, 1080)), vorn == 2)
        self.assertFalse(self.uebereinander(chat, desktop, spiel).vollbild("bildschirm:DP-1", None))  # „Desktop anzeigen“

    def test_etwas_liegt_ueber_dem_spiel(self) -> None:
        def voll(oben: Fenster, vorn: int, **felder: Any) -> bool:
            oben.felder.update(felder)
            return self.uebereinander(oben, Fenster(0, 0, 1920, 1080), vorn=vorn).vollbild("bildschirm:DP-1", None)
        for vorn in (1, 2):
            self.assertFalse(voll(Fenster(100, 100, 400, 300), vorn))
            self.assertFalse(voll(Fenster(1800, 100, 900, 700), vorn))  # ragt herüber
            self.assertFalse(voll(Fenster(100, 100, 400, 300, pid=os.getpid()), vorn))  # das Hauptfenster wäre im Clip zu sehen
            self.assertTrue(voll(Fenster(1890, 100, 900, 700), vorn, _GTK_FRAME_EXTENTS=[30, 30, 30, 30]))  # nur der Schatten
            self.assertTrue(voll(Fenster(100, 100, 400, 300, sichtbar=False), vorn))
            self.assertTrue(voll(Fenster(100, 100, 400, 300), vorn, _NET_WM_STATE=["_NET_WM_STATE_HIDDEN"]))
            self.assertTrue(voll(Fenster(100, 100, 400, 300), vorn, _NET_WM_DESKTOP=[1]))
            self.assertFalse(voll(Fenster(100, 100, 400, 300), vorn, _NET_WM_DESKTOP=[0xFFFFFFFF]))
            self.assertTrue(voll(Fenster(0, 1078, 1920, 40, art="DOCK"), vorn))  # eine ausgeblendete Leiste
            self.assertIs(voll(Fenster(0, 1040, 1920, 40, art="DOCK"), vorn), vorn == 2)
            overlay = Fenster(0, 0, 1920, 1080)
            overlay.durchklickbar = True
            self.assertIs(voll(overlay, vorn), True)

    def test_benachrichtigungen_und_menues_des_spiels(self) -> None:
        def voll(*drueber: Fenster) -> bool:
            return self.uebereinander(*drueber, Fenster(0, 0, 1920, 1080), vorn=len(drueber) + 1).vollbild("bildschirm:DP-1", None)

        def gehoert_zu(nummer: int) -> Fenster:
            f = Fenster(100, 100, 400, 300)
            f.felder["WM_TRANSIENT_FOR"] = [nummer]
            return f
        self.assertTrue(voll(Fenster(1500, 20, 400, 120, art="NOTIFICATION")))
        self.assertTrue(voll(gehoert_zu(2)))
        self.assertTrue(voll(gehoert_zu(2), gehoert_zu(3)))
        self.assertTrue(voll(gehoert_zu(3), gehoert_zu(3)))
        self.assertFalse(voll(gehoert_zu(9)))
        self.assertFalse(voll(gehoert_zu(2), Fenster(100, 100, 900, 700)))  # der Dialog eines Chats
        self.assertFalse(voll(gehoert_zu(3), Fenster(100, 100, 900, 700)))

    def test_ohne_knopf_und_ohne_fokus_kein_vollbild(self) -> None:
        """Ein Overlay oder eine Anzeige auf dem Desktop füllt alles, bekommt aber nie den Fokus. Dahinter läge sonst dauernd der Desktop."""
        anzeige, chat = Fenster(0, 0, 1920, 1080), Fenster(2000, 100, 900, 700)
        anzeige.felder["_NET_WM_STATE"] = ["_NET_WM_STATE_SKIP_TASKBAR"]
        self.assertFalse(self.uebereinander(anzeige, chat, vorn=2).vollbild("bildschirm:DP-1", None))
        self.assertTrue(self.uebereinander(anzeige, chat, vorn=1).vollbild("bildschirm:DP-1", None))

    def test_name_vom_aufgenommenen_bildschirm(self) -> None:
        """Wer nebenan im Chat schreibt, meint trotzdem das Spiel: Der Clip soll nicht nach dem Chat heißen."""
        spiel, chat, klein = (Fenster(*m, klasse=(k, k)) for *m, k in ((0, 0, 1920, 1080, "Spiel"), (2000, 100, 900, 700, "Chat"), (100, 100, 400, 300, "Notiz")))
        for art, bereich, name in (("bildschirm:DP-1", None, "Spiel"), ("bereich", [100, 100, 400, 300], "Spiel"), ("fenster", None, "Chat"),
                                   ("bildschirm", None, "Chat"), ("bildschirm:weg", None, "Chat")):
            with self.subTest(art=art):
                self.assertEqual(programm_auf(self.uebereinander(chat, spiel), art, bereich), name)
        self.assertEqual(programm_auf(self.uebereinander(chat, klein, spiel), "bildschirm:DP-1"), "Spiel")  # es ist daneben zu sehen
        klein.felder["_NET_WM_STATE"] = ["_NET_WM_STATE_MAXIMIZED_HORZ", "_NET_WM_STATE_MAXIMIZED_VERT"]
        self.assertEqual(programm_auf(self.uebereinander(chat, klein, spiel), "bildschirm:DP-1"), "Chat")
        desktop = Fenster(0, 0, 4480, 1440, art="DESKTOP")
        self.assertEqual(programm_auf(self.uebereinander(chat, desktop, spiel), "bildschirm:DP-1"), "Chat")

    def test_merkt_wenn_nebenan_etwas_herueberkommt(self) -> None:
        """Der Chat liegt im Stapel über dem Spiel. Schiebt ihn jemand auf dessen Bildschirm, meldet das nur sein eigenes Fenster."""
        chat, spiel = Fenster(2000, 100, 900, 700), Fenster(0, 0, 1920, 1080)
        lauscht: list[Fenster] = []
        for f in (chat, spiel):
            f.change_attributes = lambda f=f, **w: (lauscht.append if w["event_mask"] else lauscht.remove)(f)  # type: ignore[method-assign]
        b = self.uebereinander(chat, spiel)
        self.assertTrue(b.vollbild("bildschirm:DP-1", None))
        self.assertEqual(lauscht, [chat, spiel])
        vorher = spiel.gefragt
        b.ereignisse = [SimpleNamespace(window=chat, atom="_NET_WM_NAME")]  # „(3) Chat“
        self.assertTrue(b.vollbild("bildschirm:DP-1", None))
        self.assertEqual(spiel.gefragt, vorher)
        chat.masse = (1000, 100, 900, 700)
        b.ereignisse = [SimpleNamespace(window=chat)]
        self.assertFalse(b.vollbild("bildschirm:DP-1", None))
        self.assertEqual(lauscht, [chat])
        chat.masse = (2000, 100, 900, 700)
        b.ereignisse = [SimpleNamespace(window=chat)]
        self.assertTrue(b.vollbild("bildschirm:DP-1", None))
        b.stapel = [1, 2]
        b.ereignisse = [SimpleNamespace(window=b._wurzel, atom="_NET_CLIENT_LIST_STACKING")]
        self.assertTrue(b.vollbild("bildschirm:DP-1", None))
        self.assertEqual(lauscht, [spiel])

    def test_fragt_nur_nach_wenn_sich_etwas_tut(self) -> None:
        f = Fenster(0, 0, 1920, 1080)
        b = self.vorn(f, "FULLSCREEN")
        self.assertTrue(b.vollbild("fenster", None))
        vorher = f.gefragt
        b.ereignisse = [SimpleNamespace(window=b._wurzel, atom="_NET_CLIENT_LIST")]
        for _ in range(5):
            self.assertTrue(b.vollbild("fenster", None))
        self.assertEqual((f.gefragt, b.ereignisse), (vorher, []))
        f.felder["_NET_WM_STATE"] = ["_NET_WM_STATE_MAXIMIZED_HORZ", "_NET_WM_STATE_MAXIMIZED_VERT"]
        b.ereignisse = [SimpleNamespace(window=f, atom="_NET_WM_STATE")]
        self.assertFalse(b.vollbild("fenster", None))
        b.vorn = 0
        b.ereignisse = [SimpleNamespace(window=b._wurzel, atom="_NET_ACTIVE_WINDOW")]
        b.quelle("bildschirm", None)
        self.assertEqual(b.ereignisse, [])  # auch wer nur nach der Quelle fragt, leert sie
        self.assertFalse(b.vollbild("fenster", None))


if __name__ == "__main__":
    unittest.main()
