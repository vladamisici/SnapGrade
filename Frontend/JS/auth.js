// Validare autentificare și înregistrare SnapGrade

document.addEventListener("DOMContentLoaded", () => {
  const loginForm = document.getElementById("loginForm");
  const roleChips = document.querySelectorAll(".role-chip");
  let selectedRole = "profesor";

  roleChips.forEach((chip) => {
    chip.addEventListener("click", () => {
      roleChips.forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      selectedRole = chip.getAttribute("data-role") || "profesor";
      const emailInput = document.getElementById("email");
      if (emailInput) {
        emailInput.placeholder =
          selectedRole === "student" ? "student@exemplu.ro" : "profesor@exemplu.ro";
      }
    });
  });

  if (loginForm) {
    loginForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const email = document.getElementById("email").value.trim();
      const password = document.getElementById("password").value;
      const alertBox = document.getElementById("login-alert");

      const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
      const passwordRegex = /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[\W_]).{7,}$/;

      if (!emailRegex.test(email)) {
        alertBox.textContent = "Adresă de email invalidă. Introdu un email valid (ex: nume@exemplu.ro).";
        alertBox.className = "alert-box show alert-err";
        return;
      }

      if (!passwordRegex.test(password)) {
        alertBox.textContent =
          "Parola trebuie să aibă minim 7 caractere: literă mare, literă mică, cifră și caracter special.";
        alertBox.className = "alert-box show alert-err";
        return;
      }

      alertBox.textContent = "Autentificare reușită! Se deschide aplicația SnapGrade...";
      alertBox.className = "alert-box show alert-ok";
      const target = selectedRole === "student" ? "student_portal.html" : "dashboard.html";
      setTimeout(() => {
        window.location.href = target;
      }, 600);
    });
  }

  // Validare Register
  const registerForm = document.getElementById("registerForm");
  if (registerForm) {
    registerForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const username = document.getElementById("reg-username").value.trim();
      const email = document.getElementById("reg-email").value.trim();
      const pass = document.getElementById("reg-password").value;
      const confirm = document.getElementById("reg-confirm").value;
      const genderChecked = document.querySelector('input[name="gender"]:checked');
      const alertBox = document.getElementById("register-alert");

      const errors = [];
      if (username.length < 3) errors.push("Numele trebuie să aibă minim 3 caractere.");
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) {
        errors.push("Introdu o adresă de email validă.");
      }
      if (!/^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[\W_]).{7,}$/.test(pass)) {
        errors.push("Parola necesită minim 7 caractere (literă mare, mică, cifră și simbol).");
      }
      if (pass !== confirm) errors.push("Parolele nu coincid.");
      if (!genderChecked) errors.push("Selectează opțiunea pentru gen.");

      if (errors.length) {
        alertBox.textContent = errors.join(" ");
        alertBox.className = "alert-box show alert-err";
        return;
      }

      alertBox.textContent = "Cont înregistrat cu succes în SnapGrade! Redirecționare la Login...";
      alertBox.className = "alert-box show alert-ok";
      setTimeout(() => {
        window.location.href = "login.html";
      }, 850);
    });
  }
});
