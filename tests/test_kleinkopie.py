"""„Klein kopieren“: wann gerechnet, kopiert, gefragt und aufgeräumt wird; einmal mit echtem FFmpeg."""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from clipping import ablauf, kleinkopie, umwandler
from clipping.einstellungen import VORGABEN, gueltig
from clipping.gemeinsam import DAUER, clip_notiz, klein_knopf, kopiert_zu_gross, lesezeit, pruefe_nachricht
from clipping.kleinkopie import Kleinkopie

MB = 1_000_000


class Ablage:
    def __init__(self) -> None:
        self.nummer, self.liegt, self.geht = 1, None, True

    def stand(self) -> int:
        return self.nummer

    def lege(self, pfade: list[Path]) -> bool:
        if not self.geht or not all(p.is_file() for p in pfade):
            return False
        self.nummer, self.liegt = self.nummer + 1, pfade[0]
        return True

    def enthaelt(self, pfad: Path) -> bool:
        return pfad == self.liegt


def mach(pfad: Path, mb: float) -> Path:
    """Aufgebaut wie eine MP4-Datei, nur ohne Inhalt."""
    pfad.parent.mkdir(parents=True, exist_ok=True)
    kopf, laenge = b"\0\0\0\x08ftyp\0\0\0\x08moov", int(mb * MB)
    with open(pfad, "wb") as f:
        f.write(kopf + (laenge - len(kopf)).to_bytes(4, "big") + b"mdat")
        f.truncate(laenge)  # belegt keinen Platz
        f.seek(laenge - 1)
        f.write(b"x")
    return pfad


def fach(nummer: int, name: str = "Clip.mp4") -> str:
    """So heißt das Fach für eine Datei `name`."""
    return f"{nummer:016x}" + hashlib.sha256(name.encode()).hexdigest()[:8]


class Basis(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.ordner, self.klein = Path(t.name) / "clips", Path(t.name) / "zwischen" / "klein"
        self.gross, self.kurz = mach(self.ordner / "Übung.mkv", 21), mach(self.ordner / "kurz.mp4", 20)
        self.werte = {"klein_groesse": 20, "wasserzeichen": False}
        einstellungen = mock.MagicMock(ordner=lambda: self.ordner)
        einstellungen.__getitem__.side_effect = self.werte.__getitem__
        self.ablage, self.umwandler, self.gesendet, self.toasts, self.fenster = Ablage(), mock.Mock(), [], [], []
        self.k = Kleinkopie(self.umwandler, self.klein, einstellungen, self.ablage, self.gesendet.append, self.toasts.append,
                            lambda text, pfad: self.fenster.append(text))

    def auftrag(self) -> umwandler.Auftrag:
        return self.umwandler.starte.call_args.args[0]

    def stand(self) -> Any:
        return self.gesendet[-1]["klein"] if self.gesendet else None

    def fertig(self, mb: float = 19) -> Path:
        a = self.auftrag()
        ergebnis = mach(a.ordner / f"{a.stamm}.mp4", mb)
        self.k.ereignis("fertig", {"id": a.id, "pfad": ergebnis})
        return ergebnis


class Kopieren(Basis):
    def test_klein_genug(self) -> None:
        self.k.kopiere(self.kurz)
        self.assertEqual((self.ablage.liegt, self.toasts), (self.kurz, ["Schon klein genug. In die Zwischenablage kopiert"]))
        self.umwandler.starte.assert_not_called()
        self.assertFalse(self.klein.exists())
        self.assertFalse(self.k.kopiere(self.ordner / "weg.mp4"))  # den Satz dazu sagt der Ablauf
        self.assertEqual(len(self.toasts), 1)

    def test_zu_gross_und_nur_einmal_gerechnet(self) -> None:
        self.k.kopiere(self.gross)
        a = self.auftrag()
        self.assertEqual((a.quelle, a.stamm, a.format, a.groesse, a.ordner.parent), (self.gross, "Übung", "mp4", 20, self.klein))
        self.assertEqual(self.umwandler.starte.call_args.kwargs, {"vorn": True})
        self.assertEqual(self.stand(), {"pfad": str(self.gross), "name": "Übung", "zustand": "wartet", "anteil": 0.0, "text": ""})
        self.assertTrue(self.k.in_arbeit(self.gross))
        self.k.ereignis("laeuft", {"id": a.id, "anteil": 0.5})
        self.k.ereignis("laeuft", {"id": "d1", "anteil": 0.9})  # gehört der Seite „Umwandeln“
        self.assertEqual((self.stand()["zustand"], self.stand()["anteil"]), ("laeuft", 0.5))
        self.k.kopiere(self.gross)
        self.k.kopiere(mach(self.ordner / "anderer.mp4", 30))
        self.assertEqual(self.toasts, ["Dieser Clip wird schon verkleinert.", "Es wird noch ein anderer Clip verkleinert."])
        ergebnis = self.fertig()
        self.assertEqual((self.ablage.liegt, ergebnis.name, self.stand()), (ergebnis, "Übung.mp4", None))
        self.assertEqual((self.toasts[-1], self.fenster), ("Kleine Fassung in die Zwischenablage kopiert", ["Kleine Fassung in die Zwischenablage kopiert"]))
        self.assertFalse(self.k.in_arbeit(self.gross))
        self.ablage.liegt = None
        self.k.kopiere(self.gross)
        self.assertEqual(self.ablage.liegt, ergebnis)
        self.umwandler.starte.assert_called_once()
        self.werte["klein_groesse"] = 10  # andere Grenze, anderer Inhalt: beides rechnet neu
        self.k.kopiere(self.gross)
        self.assertEqual((self.umwandler.starte.call_count, self.auftrag().groesse), (2, 10))
        self.fertig(9)
        self.werte["klein_groesse"] = 20
        os.utime(self.gross, (1000, 1000))
        self.k.kopiere(self.gross)
        self.assertEqual(self.umwandler.starte.call_count, 3)

    def test_inzwischen_etwas_anderes_kopiert(self) -> None:
        self.k.kopiere(self.gross)
        self.k.kopiere(self.kurz)  # der Rest bleibt bedienbar
        ergebnis = self.fertig()
        self.assertEqual(self.ablage.liegt, self.kurz)
        self.assertEqual(self.stand()["zustand"], "fertig")
        self.assertIn("inzwischen etwas anderes", self.stand()["text"])
        self.assertEqual(self.fenster, ["Die kleine Fassung ist fertig. Kopieren kannst du sie in Clipsel."])
        neu = self.gross.rename(self.ordner / "neu.mkv")
        self.k.umbenannt(self.gross, neu)
        self.assertEqual(self.stand()["name"], "neu")
        self.k.kopiere(neu)  # der Knopf in der Zeile
        self.assertEqual((self.ablage.liegt, self.stand()), (ergebnis, None))
        self.umwandler.starte.assert_called_once()

    def test_kopieren_geht_nicht(self) -> None:
        self.k.kopiere(self.gross)
        self.ablage.geht = False
        ergebnis = self.fertig()
        self.assertEqual((self.stand()["zustand"], self.stand()["text"]), ("fertig", "„Übung“ ist jetzt klein genug, aber das Kopieren ging nicht."))
        self.k.kopiere(self.gross)
        self.assertEqual((self.toasts, self.stand()["zustand"]), (["Kopieren ging nicht"], "fertig"))
        self.ablage.geht = True
        self.k.kopiere(self.gross)
        self.assertEqual((self.ablage.liegt, self.stand()), (ergebnis, None))

    def test_abbrechen_und_scheitern(self) -> None:
        self.k.kopiere(self.gross)
        self.k.brich_ab()
        self.umwandler.brich_ab.assert_called_once_with(self.auftrag().id)
        self.assertEqual((self.stand(), self.toasts), (None, ["Abgebrochen"]))
        self.fertig()  # war schneller als der Abbruch
        self.assertIsNone(self.ablage.liegt)
        shutil.rmtree(self.klein)
        self.k.kopiere(self.gross)
        self.k.ereignis("gescheitert", {"id": self.auftrag().id, "text": "Der Datenträger ist voll."})
        self.assertEqual((self.stand()["zustand"], self.stand()["text"], self.fenster), ("fehler", "Der Datenträger ist voll.", ["Der Datenträger ist voll."]))
        self.k.brich_ab()
        self.assertIsNone(self.stand())
        self.umwandler.brich_ab.assert_called_once()

    def test_beschaedigte_fassung(self) -> None:
        """Nach einem Stromausfall stimmt die Größe oft, aber das Ende sind Nullen. So etwas darf niemand verschicken."""
        self.k.kopiere(self.gross)
        ergebnis = self.fertig()
        heil = ergebnis.read_bytes()
        for nummer, daten in enumerate((heil[:9 * MB] + bytes(len(heil) - 9 * MB), heil[:-5 * MB], bytes(len(heil)), heil[:16], heil[:20]), 2):
            ergebnis.write_bytes(daten)
            self.ablage.liegt = None
            self.k.kopiere(self.gross)
            self.assertIsNone(self.ablage.liegt)
            self.assertEqual(self.umwandler.starte.call_count, nummer)
            self.assertFalse(ergebnis.exists(), "sonst hieße die neue „Übung (2).mp4“")
            self.fertig()
            self.assertEqual(self.ablage.liegt, ergebnis)

    def test_andere_grenze_waehrend_gerechnet_wird(self) -> None:
        self.k.kopiere(self.gross)
        erster = self.auftrag().id
        self.werte["klein_groesse"] = 10
        self.k.kopiere(self.gross)
        self.umwandler.brich_ab.assert_called_once_with(erster)
        self.assertEqual((self.auftrag().groesse, self.toasts), (10, []))
        self.k.ereignis("abgebrochen", {"id": erster})
        self.assertEqual(self.stand()["zustand"], "wartet")
        ergebnis = self.fertig(9)
        self.assertEqual(self.ablage.liegt, ergebnis)

    def test_wasserzeichen(self) -> None:
        """Nach dem Umschalten darf keine Fassung mit dem falschen Zustand in die Zwischenablage kommen."""
        s = self.gross.stat()
        ohne = hashlib.sha256(f"{s.st_size}\0{s.st_mtime_ns}\0{20}".encode()).hexdigest()[:16]
        self.k.kopiere(self.gross)
        self.assertEqual((self.auftrag().wasserzeichen, self.auftrag().ordner.name[:16]), (False, ohne))  # Fächer von früher gelten weiter
        klar = self.fertig()
        self.werte["wasserzeichen"] = True
        self.k.kopiere(self.gross)
        self.assertEqual((self.umwandler.starte.call_count, self.auftrag().wasserzeichen), (2, True))
        gezeichnet = self.fertig()
        self.assertNotEqual(klar, gezeichnet)
        for an, soll in ((False, klar), (True, gezeichnet)):
            self.werte["wasserzeichen"] = an
            self.k.kopiere(self.gross)
            self.assertEqual((self.ablage.liegt, self.umwandler.starte.call_count), (soll, 2))
        self.k.kopiere(self.kurz)  # klein genug, aber noch ohne Zeichen
        self.assertEqual((self.auftrag().quelle, self.auftrag().wasserzeichen, self.auftrag().groesse), (self.kurz, True, 20))
        erster = self.auftrag().id
        self.werte["wasserzeichen"] = False  # umgeschaltet, während noch gerechnet wird
        self.k.kopiere(self.kurz)
        self.assertEqual(self.ablage.liegt, self.kurz)
        self.werte["wasserzeichen"] = True
        self.k.brich_ab()
        self.k.kopiere(self.gross)
        self.ablage.liegt = None
        self.k.vergiss(self.gross, s)
        self.assertFalse(klar.exists() or gezeichnet.exists())
        self.k.ereignis("abgebrochen", {"id": erster})

    def test_umschalten_waehrend_gerechnet_wird(self) -> None:
        self.k.kopiere(self.gross)
        erster = self.auftrag().id
        self.werte["wasserzeichen"] = True
        self.k.kopiere(self.gross)
        self.umwandler.brich_ab.assert_called_once_with(erster)
        self.assertTrue(self.auftrag().wasserzeichen)
        self.werte["wasserzeichen"] = False
        self.k.kopiere(self.gross)
        self.assertFalse(self.auftrag().wasserzeichen)

    def test_nachrichten_und_einstellung(self) -> None:
        self.assertEqual(pruefe_nachricht('{"typ": "klein_kopieren", "pfad": "/a"}'), ("klein_kopieren", {"pfad": "/a"}))
        self.assertIsNone(pruefe_nachricht('{"typ": "klein_kopieren", "pfad": 1}'))
        self.assertEqual(pruefe_nachricht('{"typ": "klein_abbrechen"}'), ("klein_abbrechen", {}))
        self.assertEqual(VORGABEN["klein_groesse"], 20)
        for groesse in umwandler.GROESSE:
            self.assertEqual(gueltig("klein_groesse", groesse), groesse > 0)  # „Egal“ hätte hier keinen Sinn
        self.assertFalse(gueltig("klein_groesse", 20.0) or gueltig("klein_groesse", "20"))


class Aufraeumen(Basis):
    def fassung(self, nummer: int, alter: float, mb: float = 19) -> Path:
        datei = mach(self.klein / fach(nummer) / "Clip.mp4", mb)
        os.utime(datei, (time.time() - alter,) * 2)
        return datei

    def test_nur_altes_und_nie_das_letzte(self) -> None:
        tag = 86400.0
        letzte = self.fassung(1, 90 * tag)
        self.k.raeume()
        self.assertTrue(letzte.exists(), "kann noch in der Zwischenablage stehen")
        jung, alt, zukunft = self.fassung(2, tag), self.fassung(3, 4 * tag), self.fassung(4, -9 * tag)
        self.k.raeume()
        self.assertEqual([p.exists() for p in (letzte, jung, alt)], [False, True, False])
        self.assertFalse(alt.parent.exists())
        self.assertTrue(zukunft.exists())  # hier die neueste

    def test_hoechstens_ein_gigabyte(self) -> None:
        frisch = [self.fassung(i, 60 * i, 50) for i in range(1, 31)]
        aelter = [self.fassung(100 + i, 7200 + i, 50) for i in range(5)]
        self.k.raeume()
        self.assertTrue(all(p.exists() for p in frisch))
        self.assertFalse(any(p.exists() for p in aelter))

    def test_nur_eigenes(self) -> None:
        self.fassung(1, 0)
        alt = self.fassung(2, 1e7)
        bleibt = [mach(self.klein / "Mein Ordner" / "a.mp4", 1), mach(self.klein / "b.mp4", 1), mach(alt.with_name("notiz.txt"), 1),
                  mach(self.klein / fach(3) / "sub" / "c.mp4", 1)]
        for p in bleibt:
            os.utime(p, (1000, 1000))
        halb = mach(self.klein / fach(4) / f".{'a1' * 16}.teil", 1)
        if sys.platform != "win32":
            (self.klein / fach(5)).symlink_to(self.ordner)
        clips = {p.name for p in self.ordner.iterdir()}
        self.k.raeume()
        self.assertFalse(alt.exists() or halb.parent.exists())
        self.assertTrue(all(p.exists() for p in bleibt))
        self.assertEqual({p.name for p in self.ordner.iterdir()}, clips)
        self.ordner = self.fassung(6, 1e7).parent  # selbst wenn jemand sein Fach zum Clip-Ordner macht
        self.k.raeume()
        self.assertTrue((self.ordner / "Clip.mp4").exists())

    def test_was_andere_daneben_speichern(self) -> None:
        """Ein Schnittprogramm, in das jemand die kleine Fassung einfügt, legt sein Ergebnis oft in denselben Ordner."""
        self.k.kopiere(self.gross)
        ergebnis, s = self.fertig(), self.gross.stat()
        fremd, zweite = mach(ergebnis.with_name("Übung-00.05.mp4"), 1), mach(ergebnis.with_name("Übung (2).mp4"), 1)
        for p in (ergebnis, fremd, zweite):
            os.utime(p, (1000, 1000))
        self.fassung(1, 0)
        self.ablage.liegt = None
        self.k.raeume()
        self.assertEqual([p.exists() for p in (ergebnis, zweite, fremd)], [False, False, True])
        self.k.raeume()
        self.k.vergiss(self.gross, s)
        self.k.kopiere(self.gross)
        self.assertTrue(fremd.exists())

    @unittest.skipIf(sys.platform == "win32", "siehe test_verbindung")
    def test_verknuepfung_statt_fach(self) -> None:
        self.verknuepft(lambda link, ziel: link.symlink_to(ziel))

    @unittest.skipUnless(sys.platform == "win32", "nur unter Windows")
    def test_verbindung(self) -> None:
        import _winapi

        try:
            self.verknuepft(lambda link, ziel: _winapi.CreateJunction(str(ziel), str(link)))
        except OSError as fehler:
            if fehler.winerror != 50:  # ERROR_NOT_SUPPORTED: Wine kann das nicht
                raise
            self.skipTest("Verbindungen gehen hier nicht")

    def test_verbindung_ist_kein_ordner(self) -> None:
        """So sieht `lstat` unter Windows eine Verbindung: ein Ordner mit FILE_ATTRIBUTE_REPARSE_POINT."""
        for attribute, echt in ((0x10, True), (0x410, False)):
            with mock.patch("os.lstat", return_value=mock.Mock(st_mode=0o040777, st_file_attributes=attribute)):
                self.assertIs(kleinkopie._echt(self.klein), echt)

    def verknuepft(self, lege_an: Any) -> None:
        """Führt ein Fach woandershin, bleibt dort alles liegen, auch was genauso heißt."""
        self.k.kopiere(self.gross)
        eigen, s = self.fertig(), self.gross.stat()
        self.ablage.liegt = None
        self.fassung(1, 0)
        eigen.unlink()
        eigen.parent.rmdir()
        clip = mach(self.ordner / "Übung.mp4", 30)
        os.utime(clip, (1000, 1000))
        lege_an(eigen.parent, self.ordner)
        self.assertTrue(eigen.exists(), "der Weg über das Fach führt zum Clip")
        self.k.raeume()
        self.k.vergiss(self.gross, s)
        self.k.kopiere(self.gross)
        self.assertTrue(clip.exists() and self.kurz.exists())

    def test_was_in_der_zwischenablage_steht_bleibt(self) -> None:
        """Auch wenn eine Fassung wegen einer falsch gestellten Uhr neuer aussieht."""
        self.fassung(1, -300 * 86400)
        alt, drin = self.fassung(2, 1e7), self.fassung(3, 9 * 86400)
        self.ablage.liegt = drin
        self.k.raeume()
        self.assertEqual((alt.exists(), drin.exists()), (False, True))

    def test_was_entsteht_bleibt(self) -> None:
        self.k.kopiere(self.gross)
        halb = mach(self.auftrag().ordner / f".{'b2' * 16}.teil", 1)
        self.k.raeume()
        self.assertTrue(halb.exists())

    def test_mit_dem_clip_geloescht(self) -> None:
        self.k.kopiere(self.gross)
        ergebnis, s = self.fertig(), self.gross.stat()
        self.k.vergiss(self.gross, s)
        self.assertTrue(ergebnis.exists(), "steht noch in der Zwischenablage")
        self.ablage.liegt = None
        self.k.vergiss(self.gross, s)
        self.assertFalse(ergebnis.parent.exists())

    def test_geloescht_nach_neustart_und_umbenennen(self) -> None:
        """Unter Windows überlebt die Zwischenablage das Programm. Und ein neuer Name darf keine Fassung vergessen lassen."""
        self.k.kopiere(self.gross)
        ergebnis = self.fertig()
        neu = self.gross.rename(self.ordner / "neu.mkv")
        s = neu.stat()
        self.k = Kleinkopie(self.umwandler, self.klein, self.k._einstellungen, self.ablage, self.gesendet.append, self.toasts.append, mock.Mock())
        self.k.vergiss(neu, s)
        self.assertTrue(ergebnis.exists(), "steht noch in der Zwischenablage")
        self.ablage.liegt = None
        self.k.vergiss(self.kurz, self.kurz.stat())
        self.assertTrue(ergebnis.exists(), "gehört zu einem anderen Clip")
        self.k.vergiss(neu, s)
        self.assertFalse(ergebnis.parent.exists())

    def test_geloescht_waehrend_gerechnet_wird(self) -> None:
        """Der Papierkorb arbeitet nebenher. Bis er bei diesem Clip ist, kann das Verkleinern schon laufen."""
        self.k.kopiere(self.gross)
        a, s = self.auftrag(), self.gross.stat()
        self.k.vergiss(self.gross, s)
        self.k.geloescht(self.gross)
        self.umwandler.brich_ab.assert_called_once_with(a.id)
        ergebnis = self.fertig()  # war schneller als der Abbruch
        self.assertEqual((ergebnis.exists(), self.ablage.liegt, self.stand()), (False, None, None))
        self.k.kopiere(self.gross)
        self.ablage.nummer += 1
        ergebnis = self.fertig()  # wartet auf „Kopieren“
        self.k.geloescht(self.gross)
        self.assertFalse(ergebnis.exists())


class AmClipfenster(unittest.TestCase):
    """„Klein kopieren“ im kleinen Fenster nach dem Speichern: was der Ablauf dort zeigt."""

    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.clip = mach(Path(t.name) / "a.mp4", 21)
        a = self.a = ablauf.Ablauf.__new__(ablauf.Ablauf)
        a.endet, a.messung, a.einstellungen = False, None, mock.MagicMock(ordner=lambda: self.clip.parent)
        self.werte = {**VORGABEN, "klein_groesse": 20}
        a.einstellungen.__getitem__.side_effect = self.werte.__getitem__
        a.fenster, a.clipfenster, a.werkbank, a.umwandler, a.lade_clips = (mock.Mock() for _ in range(5))
        a.ablage = Ablage()
        a.klein = Kleinkopie(a.umwandler, Path(t.name) / "klein", a.einstellungen, a.ablage, a.zeige_klein, a.toast, a.zeige_hinweis)
        a.clipfenster.gezeigt.return_value = str(self.clip)

    def melde(self, art: str, **daten: Any) -> None:
        self.a.klein.ereignis(art, {"id": self.a.umwandler.starte.call_args.args[0].id, **daten})

    def test_knopf_nur_wenn_noetig(self) -> None:
        for groesse, knopf in ((20 * MB, False), (20 * MB + 1, True)):
            self.a.zeige_clip({"pfad": str(self.clip), "bytes": groesse}, {})
            self.assertIs(self.a.clipfenster.zeige.call_args.args[0]["klein"], knopf)

    def test_sagt_wenn_die_kopie_zu_gross_ist(self) -> None:
        """Sonst fügt jemand den Clip in einen Chat ein, und der lehnt ihn ab."""
        a, satz = self.a, "Kopiert, 20 MB groß. Zum Verschicken nimm „Klein kopieren“."
        clip = {"pfad": str(self.clip), "bytes": 21 * MB}
        self.assertEqual(clip_notiz({**clip, "klein": True}, True), satz)
        self.assertEqual(clip_notiz({**clip, "klein": False}, True), "Schon in der Zwischenablage")
        self.assertEqual(clip_notiz({**clip, "klein": True, "dauer": 30}, False), "0:30 lang")
        self.assertIn("1,5 GB", kopiert_zu_gross(1536 * 1024 ** 2))
        for ist_clip, grenze, text in ((True, 20, satz), (True, 50, "In die Zwischenablage kopiert"), (False, 20, "In die Zwischenablage kopiert")):
            a.werkbank.ist_clip.return_value, self.werte["klein_groesse"] = ist_clip, grenze
            a.kopiere(str(self.clip))
            self.assertEqual(a.fenster.sende.call_args.args[0], {"typ": "toast", "text": text})

    def test_speichern_und_kopieren_warnt_auch(self) -> None:
        a = self.a
        warnung = "Kopiert, 20 MB groß. Zum Verschicken nimm „Klein kopieren“."
        for ist_clip, kopieren, grenze, text in ((True, True, 20, warnung), (True, True, 50, "„a.mp4“ gespeichert und kopiert"),
                                                 (True, False, 20, "„a.mp4“ gespeichert"), (False, True, 20, "„a.mp4“ gespeichert und kopiert")):
            a.werkbank.ist_clip.return_value, self.werte["klein_groesse"] = ist_clip, grenze
            a.schnitt_fertig(self.clip, kopieren)
            self.assertEqual(a.fenster.sende.call_args.args[0], {"typ": "toast", "text": text})

    def test_leiser_start_meldet_die_belegte_taste(self) -> None:
        """Beim Anmelden ist kein Fenster offen, in dem es stünde."""
        a = self.a
        a.tasten, a.anzeige, a.motor, a.platz, a.bibliothek = (mock.Mock() for _ in range(5))
        a.einstellungen.hinweis = a.bibliothek.sterne.hinweis = ""
        a.tasten.belege.return_value = {"taste_clip": "Belegt."}
        a.starte()
        a.clipfenster.hinweis.assert_not_called()
        a.starte(leise=True)
        a.clipfenster.hinweis.assert_called_once_with("Belegt.")
        a.tasten.belege.return_value = {"taste_clip": None}
        a.starte(leise=True)
        a.clipfenster.hinweis.assert_called_once()

    def test_lange_meldungen_bleiben_laenger(self) -> None:
        self.assertEqual(lesezeit("Kurz."), DAUER / 2)
        self.assertGreater(lesezeit("x" * 180), 9)

    def test_klick_und_fortschritt(self) -> None:
        a, clip = self.a, {"pfad": str(self.clip)}
        a.clip_aktion("klein_kopieren", clip)
        self.assertEqual(a.clipfenster.klein.call_args.args[0]["zustand"], "wartet")
        self.melde("laeuft", anteil=0.5)
        self.assertEqual(a.clipfenster.klein.call_args.args[0]["anteil"], 0.5)
        ergebnis = mach(a.umwandler.starte.call_args.args[0].ordner / "a.mp4", 19)
        self.melde("fertig", pfad=ergebnis)
        self.assertEqual((a.ablage.liegt, a.clipfenster.klein.call_args.args[0]), (ergebnis, None))
        a.clipfenster.notiz.assert_called_once_with("Kleine Fassung in die Zwischenablage kopiert")
        a.clip_aktion("klein_kopieren", clip)  # noch einmal: gleich fertig, und auch das steht im Fenster
        self.assertEqual(a.clipfenster.notiz.call_count, 2)
        a.nachricht("klein_kopieren", clip)  # von der Seite aus steht es nur dort
        self.assertEqual(a.clipfenster.notiz.call_count, 2)
        a.clipfenster.hinweis.assert_not_called()

    def test_fenster_eines_anderen_clips_bleibt_stehen(self) -> None:
        """Zwei Clips kurz nacheinander: Die Meldung zum ersten nahm dem zweiten sein Fenster samt Knöpfen weg."""
        a = self.a
        a.clip_aktion("klein_kopieren", {"pfad": str(self.clip)})
        a.clipfenster.gezeigt.return_value = "/x/b.mp4"
        self.melde("gescheitert", text="Der Datenträger ist voll.")
        a.clipfenster.notiz.assert_called_once_with("Der Datenträger ist voll. („a“)")
        a.clipfenster.gezeigt.return_value = None
        a.clip_aktion("klein_kopieren", {"pfad": str(self.clip)})
        self.melde("gescheitert", text="Der Datenträger ist voll.")
        a.clipfenster.hinweis.assert_called_once_with("Der Datenträger ist voll.")
        self.werte["fenster_zeigen"] = False
        a.zeige_hinweis("x", self.clip)
        a.clipfenster.hinweis.assert_called_once()

    def test_beschriftung(self) -> None:
        clip, stand = {"pfad": "/a"}, {"pfad": "/a", "zustand": "laeuft", "anteil": 0.42}
        self.assertEqual(klein_knopf(stand, clip), ("42 %", 0.42))
        self.assertEqual(klein_knopf({**stand, "zustand": "wartet", "anteil": 0.0}, clip), ("Wartet …", 0.0))
        for anderer in (None, {**stand, "pfad": "/b"}, {**stand, "zustand": "fertig"}, {**stand, "zustand": "fehler"}):
            self.assertEqual(klein_knopf(anderer, clip), ("Klein kopieren", None))


@unittest.skipUnless(shutil.which("ffmpeg"), "braucht FFmpeg")
class Echt(Basis):
    def test_mit_ffmpeg(self) -> None:
        self.gross.unlink()
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=4,noise=alls=60:allf=t", "-f", "lavfi", "-i",
                        "sine=d=4", "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "26M", "-minrate", "26M", "-maxrate", "26M", "-bufsize", "26M",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", str(self.gross)], check=True, timeout=120)
        self.assertGreater(self.gross.stat().st_size, 10 * MB)
        vorher = (self.gross.stat().st_mtime_ns, self.gross.stat().st_size)
        self.werte["klein_groesse"] = 10
        ende = threading.Event()

        def melde(art: str, daten: dict) -> None:
            self.k.ereignis(art, daten)
            if art != "laeuft":
                ende.set()
        self.k._umwandler = u = umwandler.Umwandler(melde)
        self.addCleanup(u.beende)
        self.k.kopiere(self.gross)
        self.assertTrue(ende.wait(120))
        assert self.ablage.liegt is not None, self.gesendet[-1]
        self.assertEqual((self.ablage.liegt.name, self.ablage.liegt.parent.parent), ("Übung.mp4", self.klein))
        self.assertLessEqual(self.ablage.liegt.stat().st_size, 10 * MB)
        self.assertEqual([p.name for p in self.ablage.liegt.parent.iterdir()], ["Übung.mp4"])
        self.assertEqual((self.gross.stat().st_mtime_ns, self.gross.stat().st_size), vorher)
        self.ablage.liegt = None
        self.k.kopiere(self.gross)
        self.assertIsNotNone(self.ablage.liegt, "eine echte Datei gilt als heil")


if __name__ == "__main__":
    unittest.main()
