# Notlar

Görevlerin sahibi Omarchy Focus. Clar Agent sohbet üzerinden karar verir, çalışma notları ve proje bağlamını yerelde tutar. SQLite tam metin araması yalnız seçili proje dosyasını okur. Kalıcı notlar göreve veya projeye bağlıdır.

## Son kararlar

- 23 Aralık 2026 · Sohbet merkezli ajan döngüsüne geçildi (`clar_agent/agent.py`, `clar_agent/proposals.py`). Mesaj doğrudan ajana gider; yerel görev/sayaç/proje okuma araçları sekme bazlı açık izinle çalışır; tüm yazma ve masaüstü işlemleri tek kullanımlık sunucu önerisi ve kullanıcı onayı gerektirir.
- 23 Aralık 2026 · Birincil model `gemini-helium` olarak korundu. Ücretsiz kota (`429`) veya geçici yoğunluk (`503`) durumunda aynı anahtarla `gemini-3-flash-preview` → `gemini-3.8-flash` → `gemini-2.5-flash` yedek sırasına geçilir; kısa bekleme sonrası tekrar Helium denenir.
- 23 Aralık 2026 · İlk sürüm çevrimdışı görev planlayıcı ve MCP salt okunur araçları korundu.

## Sonraki adım

Gerçek günlük sohbet akışını ve `prepare` (yeni deney klasörü + VS Code + görev + sayaç) deneyimini günlük kullanımda gözlemle.
