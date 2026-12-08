# Optimasi Rute Penjemputan Bahan Baku

Web simulasi untuk menyusun rute dan jadwal mingguan penjemputan bahan baku dari supplier.
Data: `Dataset SC.xlsx`, sheet `EAS` (material per supplier) dan `Kendaraan` (armada).

## Menjalankan

```
py -3.12 -m pip install -r requirements.txt
py -3.12 -m streamlit run app.py
```

## Aturan model

- Kebutuhan per material = kolom `Kapasitas Angkut` (baseline) atau `Kebutuhan (kg)` dari Excel mingguan.
- Palet per material = pembulatan ke atas `kg / Qty/Pallet`. Material berbeda tidak dicampur dalam satu palet.
  Berat tara palet tidak dihitung.
- Palet 120 x 100 cm, tidak ditumpuk, satu orientasi per box: CDE 3 palet, CDD 6 palet.
- Satu trip dibatasi jumlah palet **dan** berat. Kebutuhan satu supplier boleh dipecah ke beberapa trip.
- Biaya per trip = sewa awal + jarak x tarif per km + tenaga angkut (default 1 orang).
- Satu unit boleh beberapa trip per hari selama jam depot; default 5 hari kerja, muat 60 menit per supplier,
  bongkar di depot 30 menit, kecepatan 30 km/jam. Antrean dock di supplier tidak dimodelkan.
- Penjemputan dipadatkan ke hari paling awal: semua unit yang tersedia dipakai di Senin dulu, baru Selasa,
  dan seterusnya. Biaya dihitung per trip, jadi ini tidak mengubah total biaya. Batasi "Maksimal unit"
  untuk menyebar penjemputan ke beberapa hari. Antrean bongkar di depot juga tidak dimodelkan.
- Tujuan: total biaya paling murah, dengan syarat seluruh palet terangkut (jarak sebagai penentu jika biaya sama).
  Jika armada suatu skenario tidak cukup, palet tertinggal diminimalkan lebih dulu lalu dilaporkan.

Semua angka asumsi bisa diubah di web.

## Algoritma

| Algoritma | Cara kerja |
| --- | --- |
| Greedy Nearest Neighbour | Selalu ke supplier terdekat yang masih punya palet dan masih sempat |
| Genetic Algorithm | Evolusi urutan supplier (order crossover, mutasi, elitisme) |
| Ant Colony Optimization | Semut menyusun urutan supplier dengan feromon (MAX-MIN) |
| Particle Swarm Optimization | Partikel berupa *random keys* yang diurutkan menjadi urutan supplier |

GA, ACO, dan PSO memakai decoder yang sama (pemotongan optimal urutan palet menjadi trip dan pemilihan
jenis truk) dengan jumlah evaluasi yang sama.

Tiap algoritma ada di file sendiri (`vrp/algorithms/`) dan punya bagian hasil sendiri di web.

**Penghalus (local search)** secara default dijalankan setelah ACO dan PSO (Greedy dan GA tampil murni;
bisa diubah di web): ganti jenis truk, gabung trip, pindah dan tukar
palet antar trip. Urutan kunjungan dalam satu trip selalu dipilih yang terpendek dari semua kemungkinan.

## Struktur

- `app.py` — web Streamlit
- `vrp/` — mesin optimasi
- `riwayat/` — satu folder per simulasi (hasil, kebutuhan, Excel per algoritma)
- `cache/` — jarak dan geometri jalan dari OSRM (boleh dihapus, akan diambil ulang)
- `Optimasi_Rute_SC_EAS.ipynb` — seluruh model dan algoritma dalam satu notebook (berdiri sendiri, salinan dari
  `vrp/`; perubahan di salah satu tidak otomatis ikut ke yang lain). Hasilnya masuk ke `hasil_notebook/`
