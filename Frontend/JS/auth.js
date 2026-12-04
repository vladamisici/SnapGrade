// Autentificare si inregistrare SnapGrade — validare in browser, apoi /api/auth

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const PASSWORD_RE = /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[\W_]).{8,}$/;
const ROLE_TO_API = { profesor: "teacher", tutore: "tutor", student: "student" };

function setAlert(box, msg, ok) {
  box.textContent = msg;
  box.className = `alert-box show ${ok ? "alert-ok" : "alert-err"}`;
}

function homeFor(role) {
  return role === "student" ? "student_portal.html" : "dashboard.html";
}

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
        emailInput.placeholder = selectedRole === "student" ? "student@exemplu.ro" : "profesor@exemplu.ro";
      }
    });
  });

  if (loginForm) {
    loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const email = document.getElementById("email").value.trim();
      const password = document.getElementById("password").value;
      const alertBox = document.getElementById("login-alert");

      if (!EMAIL_RE.test(email)) {
        setAlert(alertBox, "Adresă de email invalidă. Introdu un email valid (ex: nume@exemplu.ro).", false);
        return;
      }
      if (!password) {
        setAlert(alertBox, "Introdu parola.", false);
        return;
      }

      try {
        const { user } = await API.post("/auth/login", { email, password });
        const isStudent = user.role === "student";
        if (isStudent !== (selectedRole === "student")) {
          setAlert(alertBox, `Contul este de ${isStudent ? "student" : "profesor / tutore"}; te ducem în pagina potrivită...`, true);
        } else {
          setAlert(alertBox, "Autentificare reușită! Se deschide aplicația SnapGrade...", true);
        }
        setTimeout(() => { window.location.href = homeFor(user.role); }, 600);
      } catch (err) {
        setAlert(alertBox, err.message, false);
      }
    });
  }

  const registerForm = document.getElementById("registerForm");
  if (registerForm) {
    registerForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = document.getElementById("reg-username").value.trim();
      const email = document.getElementById("reg-email").value.trim();
      const pass = document.getElementById("reg-password").value;
      const confirm = document.getElementById("reg-confirm").value;
      const role = document.getElementById("reg-role").value;
      const genderChecked = document.querySelector('input[name="gender"]:checked');
      const alertBox = document.getElementById("register-alert");

      const errors = [];
      if (name.length < 3) errors.push("Numele trebuie să aibă minim 3 caractere.");
      if (!EMAIL_RE.test(email)) errors.push("Introdu o adresă de email validă.");
      if (!PASSWORD_RE.test(pass)) errors.push("Parola necesită minim 8 caractere (literă mare, mică, cifră și simbol).");
      if (pass !== confirm) errors.push("Parolele nu coincid.");
      if (!genderChecked) errors.push("Selectează opțiunea pentru gen.");
      if (errors.length) {
        setAlert(alertBox, errors.join(" "), false);
        return;
      }

      try {
        const { user } = await API.post("/auth/register", { email, name, password: pass, role: ROLE_TO_API[role] || "student" });
        setAlert(alertBox, "Cont creat cu succes! Se deschide aplicația...", true);
        setTimeout(() => { window.location.href = homeFor(user.role); }, 850);
      } catch (err) {
        setAlert(alertBox, err.message, false);
      }
    });
  }
});
