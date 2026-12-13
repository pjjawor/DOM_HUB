# Dostęp zdalny do DomHub

Stan na 2026-12-11. Zrobiona jest **podstawa**: osobny port z logowaniem w sieci domowej. VPN i aplikacja na telefon to następny krok; poniżej opis, jak mają się dołożyć bez przebudowy.

## Jak to jest zbudowane

```
Chromebook
├─ 127.0.0.1:8080  ← kiosk (ekran dotykowy). Bez hasła. Ten port NIE wychodzi poza Chromebooka.
└─ 0.0.0.0:8443    ← dostęp zdalny (HTTPS). Zawsze logowanie. Włączany w [remote].
       ↑
       ├─ komputer w domu: https://192.168.1.x:8443
       └─ później: telefon/laptop poza domem przez VPN (Tailscale albo WireGuard)
```

O tym, czy trzeba się zalogować, decyduje **port**, na który przyszło połączenie, a nie adres IP. Dzięki temu żadne proxy ani przekierowanie nie „udaje” kiosku.

## Zabezpieczenia

| Warstwa | Co robi |
|---|---|
| Lista sieci (`allow`) | Port zdalny wpuszcza tylko sieć domową (192.168/16, 10/8, 172.16/12) i VPN (Tailscale 100.64/10, IPv6 ULA). Adres z internetu dostaje 403 jeszcze przed logowaniem. |
| Hasło | Min. 12 znaków. W `config.toml` jest tylko skrót **scrypt** (n=16384, r=8, p=1, losowa sól). Samego hasła nie zapisuje się nigdzie. |
| Blokada | 5 złych haseł z jednego adresu = blokada na 15 minut, do tego 1 s opóźnienia po każdym błędzie. |
| Sesja | Losowy token 256-bitowy w ciasteczku `HttpOnly; Secure; SameSite=Lax` (Lax: adres otwarty z innej aplikacji też jest zalogowany; przed obcymi stronami chroni sprawdzanie Origin). Na dysku tylko skrót SHA-256 (`/var/lib/domhub/remote_sessions.json`, prawa 600). Z „Zapamiętaj” sesja trwa 365 dni od **ostatniego użycia** — przedłuża się sama, więc używana przeglądarka nie loguje się ponownie (bez „Zapamiętaj”: 12 h). Strona logowania sama przechodzi do panelu, gdy przeglądarka jest zalogowana. |
| Wylogowanie | ⚙ → Dostęp zdalny: lista zalogowanych urządzeń, wylogowanie jednego albo wszystkich. Z konsoli: `hubctl remote-revoke`. |
| CSRF i WebSocket | Zmiany (POST/PUT) i WebSocket z ciasteczkiem muszą mieć nagłówek Origin z tego samego adresu. Obca strona w przeglądarce nie wyśle polecenia do panelu. |
| HTTPS | TLS 1.2+, własny certyfikat EC P-256 na 10 lat (`hubctl remote-cert`; w certyfikacie są adres IP w sieci domowej i adres Tailscale, jeśli jest). Przeglądarka raz ostrzeże o nieznanym wystawcy: porównaj odcisk SHA-256 z `hubctl remote-cert`. |
| Nagłówki | CSP, `X-Frame-Options: DENY`, `nosniff`, HSTS, `Referrer-Policy`. |
| Log | Udane i nieudane logowania trafiają do dziennika usługi (`hubctl logs`). |

## Włączenie (sieć domowa)

Na Chromebooku (przez SSH):

```bash
hubctl remote-password    # dwa razy hasło, min. 12 znaków
hubctl remote-on          # tworzy certyfikat, włącza port 8443, restartuje usługę
hubctl remote-status      # adres i zalogowane urządzenia
```

Na komputerze otwórz `https://IP-CHROMEBOOKA:8443`, zaakceptuj certyfikat (raz) i zaloguj się. Wyłączenie: `hubctl remote-off`.

## Następny krok: dostęp spoza domu (jeszcze nie zrobione)

**Nie otwieraj portu 8443 na routerze.** Panel ma logowanie, ale wystawianie go do internetu to niepotrzebne ryzyko. Do tego służy VPN.

| Opcja | Jak działa | Plusy | Minusy |
|---|---|---|---|
| **Tailscale** (zalecane na start) | Mały program na Chromebooku, telefonie i laptopie; tworzy prywatną sieć 100.x.y.z | darmowy plan prywatny, zero konfiguracji routera, aplikacje na Android/iOS/Windows | firma pośrednicząca w logowaniu do sieci (sam ruch szyfrowany end-to-end) |
| **WireGuard na routerze** | VPN wprost do domu | bez zewnętrznej firmy | router musi to umieć, publiczny IP albo DDNS, ręczne klucze |
| Headscale | Własny serwer koordynacji Tailscale | pełna kontrola | wymaga serwera – sprzeczne z zasadą „bez dodatkowego serwera” |

Adresy Tailscale (100.64.0.0/10) są już na liście `allow`, a `hubctl remote-cert` dopisze adres Tailscale do certyfikatu. Po instalacji Tailscale wystarczy otworzyć `https://100.x.y.z:8443` z telefonu. Ewentualnie `tailscale cert` daje certyfikat bez ostrzeżeń.

## Telefon

- **Teraz:** przeglądarka na telefonie w sieci domowej, potem „Dodaj do ekranu głównego”. Na wąskim ekranie otwiera się **widok prosty** (światła, gniazdka, prąd i koszty, polecenia do Mochi tekstem albo mikrofonem telefonu, nasłuch „Hej Mochi” bez dotykania, dalsza rozmowa bez powtarzania „Hej Mochi”, odpowiedzi czytane przez głośnik telefonu, pytanie rozpoznawane przez Google, telefon albo prywatnie przez DomHuba, minutniki dzwoniące na telefonie — opcje w „⚙️ Głos i rozmowa”; nasłuch działa, gdy strona jest otwarta na ekranie; przytrzymanie ikony DomHuba daje skrót „Zapytaj Mochi”); „Pełny panel” przełącza na zwykły widok, a na komputerze przycisk „📱 Widok prosty” robi odwrotnie. Wybór przeglądarka pamięta. Panel ma manifest aplikacji (`/manifest.webmanifest`) i ikonę.
- **Później (aplikacja):** zamiast ciasteczka token API.
  - `hubctl remote-token telefon` pokazuje token jeden raz.
  - Aplikacja wysyła nagłówek `Authorization: Bearer <token>` na port 8443.
  - Ma dostęp do tych samych `/api/...` i `/ws`, co panel.
  - Token odwołasz w ⚙ → Dostęp zdalny.
  - Do zrobienia przy aplikacji: przypięcie odcisku certyfikatu w aplikacji, uprawnienia tokenu (np. tylko odczyt).

## API dla klientów zdalnych

| Ścieżka | Opis |
|---|---|
| `POST /api/login` `{password, name, remember}` | logowanie przeglądarki; ustawia ciasteczko |
| `POST /api/logout` | wylogowanie tej przeglądarki |
| `GET /api/whoami` | `{local, name, kind, ip}` |
| `GET /api/remote` | stan, sieci, zalogowane urządzenia (bez skrótu hasła) |
| `POST /api/remote/revoke` `{id}` | wylogowanie urządzenia; `"*"` = wszystkie przeglądarki (tokeny zostają) |
| wszystkie inne `/api/...`, `/ws` | jak w panelu; wymagają sesji albo tokenu |

## Czego zdalnie nie ma (celowo)

- Wygaszanie i jasność ekranu działają tylko na samym Chromebooku. Zdalna przeglądarka nie usypia kiosku.
- Hasło, włączenie dostępu i tokeny ustawia się tylko z konsoli (`hubctl`), nie z panelu. Kto ma sesję, nie zmieni hasła ani nie otworzy dostępu szerzej.
