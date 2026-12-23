# Clar Agent

Yerel, Türkçe bir çalışma ve odak asistanı. Python 3.12 ve uv kullan. Önce Notes.md ve Backlog.md dosyalarını oku. AGENTS.md ile CLAUDE.md eş kalmalı.
- Gerçek Focus verisine test kaydı yazma. Testlerde HOME ve XDG yollarını geçici dizine yönlendir.
- Model yalnız öneri üretir. Masaüstü ve görev değişiklikleri kullanıcı tıklaması gerektirir. Serbest kabuk komutu çalıştırma.
- API anahtarları, kişisel proje yolları, kişisel notlar, gerçek görev ekran görüntüleri ve görevler depoya girmez. Model isteğinin kapsamını kullanıcıya göster.
- Değişiklikleri uv run pytest ve uv run ruff check ile doğrula. Yeni kararları Notes.md dosyasında tut.
