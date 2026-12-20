# Motivația alegerilor de design UI/UX — SnapGrade

## 1. Identitate vizuală și paletă de culori (Design Tokens în `:root`)
- **Albastru închis (`#0B2545`) & Auriu (`#F4B942`)**: paletă sobră, cu contrast ridicat, potrivită pentru o platformă educațională de evaluare și ușor de scanat vizual.
- **Fundal neutru deschis (`#F4F6FA`) + carduri albe (`#FFFFFF`)**: reduc oboseala oculară în sesiunile de corectare cu sute de lucrări și creează o ierarhie clară a informației.
- **Semantica culorilor OMR**:
  - Verde (`#15803D` / `#DCFCE7`): răspunsuri detectate cu încredere mare (`≥ 85%`) și lucrări evaluate.
  - Amber (`#B45309` / `#FEF3C7`): cazuri incerte trimise în coada de verificare.
  - Roșu (`#B91C1C` / `#FEE2E2`): lucrări respinse cu motiv explicit (foaie goală, bule duble, reper lipsă) și răspunsuri greșite.

## 2. Ergonomie UX pentru fluxul de evaluare
- **Confirmare cu 1 click în `review_queue.html`**: fiecare card pune preview-ul vizual al bulelor (cu gradul de umplere procentual) alături de butoanele `Confirmă A/B/C/D` și `Respinge`, minimizând timpul de verificare.
- **Cifre tabulare (`tabular-nums`)**: codurile QR, scorurile de încredere și notele (scara 1–10) se aliniază vertical în tabele pentru citire rapidă.
- **Separare pe roluri încă din Login**: comutatorul `Profesor / Tutore` vs. `Student` direcționează imediat spre fluxul relevant.

## 3. HTML5 Semantic & CSS3 Responsive
- Etichete semantice (`<header>`, `<nav>`, `<main>`, `<section>`, `<article>`, `<aside>`, `<figure>`, `<footer>`) și atribute de accesibilitate (`aria-label`, `aria-expanded`, `role="alert"`).
- Grid + Flexbox cu praguri responsive (`960px`, `860px` și `720px`): meniul devine hamburger pliabil pe mobil, cardurile KPI trec fluid de la 4 → 2 → 1 coloane, iar tabelele folosesc `.table-wrap` cu scroll orizontal controlat.
