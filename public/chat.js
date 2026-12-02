
/* =====================================================
   1. HELPERS
===================================================== */

const $ = selector => document.querySelector(selector);

const h = (tag, className, text) => {
    const element = document.createElement(tag);

    if (className) {
        element.className = className;
    }

    if (text != null) {
        element.textContent = text;
    }

    return element;
};


/* =====================================================
   2. WEBSITE LINK HANDLER
   Opens valid website URLs directly in a new tab.
===================================================== */

function normalizeUrl(value) {
    if (!value || typeof value !== "string") {
        return null;
    }

    let url = value.trim();

    // Add HTTPS when the URL has no protocol.
    if (/^(www\.)/i.test(url)) {
        url = "https://" + url;
    }

    try {
        const parsed = new URL(url, window.location.origin);

        // Allow only safe web protocols.
        if (
            parsed.protocol !== "https:" &&
            parsed.protocol !== "http:"
        ) {
            return null;
        }

        return parsed.href;

    } catch {
        return null;
    }
}


const link = (text, href, className) => {
    const safeUrl = normalizeUrl(href);

    if (!safeUrl) {
        return h("span", className, text);
    }

    const anchor = h("a", className, text);

    anchor.href = safeUrl;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";

    anchor.style.cursor = "pointer";

    return anchor;
};


/* =====================================================
   3. API REQUEST
===================================================== */

const post = async (url, body) => {
    const response = await fetch(url, {
        method: "POST",
        headers: {
            "Content-Type": "application/json"
        },
        body: JSON.stringify(body)
    });

    const data = await response.json().catch(() => ({}));

    if (
        response.status === 401 &&
        /sign in first/i.test(data.error || "")
    ) {
        location.replace("/login.html");
    }

    if (!response.ok) {
        throw new Error(
            data.error || "Something went wrong. Please try again."
        );
    }

    return data;
};


/* =====================================================
   4. CHAT SETUP
===================================================== */

const chat = $("#chat");

const SPEC = [
    "cardiology",
    "neurology",
    "oncology",
    "orthopaedics",
    "paediatrics",
    "nephrology",
    "gastroenterology",
    "liver care",
    "transplant",
    "maternity",
    "ophthalmology",
    "trauma",
    "critical care"
];

const CITY = [
    "Chennai",
    "Coimbatore",
    "Madurai",
    "Tiruchirappalli",
    "Vellore",
    "Salem",
    "Erode",
    "Thanjavur",
    "Tirunelveli"
];

SPEC.forEach(specialty => {
    $("#spec").append(
        new Option(
            specialty[0].toUpperCase() + specialty.slice(1),
            specialty
        )
    );
});

CITY.forEach(city => {
    $("#specCity").append(new Option(city, city));
});


/* =====================================================
   5. CHAT MESSAGES
===================================================== */

function say(role, text) {
    document.body.classList.add("chatting");

    const message = h("div", "msg " + role);

    let bubble = message;

    if (role === "bot") {
        bubble = h("div", "b", text);

        message.append(
            h("small", "who", "SEVILI"),
            bubble
        );
    } else {
        message.textContent = text;
    }

    chat.append(message);

    chat.scrollTop = chat.scrollHeight;

    return bubble;
}


/* =====================================================
   6. CHATBOT
===================================================== */

async function ask(question) {
    say("user", question);

    const botMessage = say("bot", "SEVILI is thinking…");

    try {
        const data = await post("/api/chat", {
            question
        });

        botMessage.textContent = data.answer;

        if (data.sources && data.sources.length) {
            const sources = h("div", "src");

            data.sources.forEach(source => {
                const label = source.city
                    ? source.name + " — " + source.city
                    : source.name;

                if (source.url) {
                    sources.append(
                        link(label, source.url, "chip")
                    );
                } else {
                    sources.append(
                        h("span", "chip", label)
                    );
                }
            });

            botMessage.append(sources);
        }

    } catch (error) {
        botMessage.textContent = error.message;
    }

    chat.scrollTop = chat.scrollHeight;
}


/* =====================================================
   7. CHAT FORM EVENTS
===================================================== */

$("#form").onsubmit = event => {
    event.preventDefault();

    const question = $("#q").value.trim();

    if (question) {
        $("#q").value = "";
        ask(question);
    }
};

document.querySelectorAll("[data-q]").forEach(button => {
    button.onclick = () => ask(button.dataset.q);
});

$("#newChat").onclick = () => {
    chat.replaceChildren();

    document.body.classList.remove("chatting");

    scrollTo(0, 0);
};


/* =====================================================
   8. HOSPITAL CARDS
===================================================== */

function card(hospital) {
    const container = h("div", "hc");

    container.append(
        h("b", "", hospital.name),

        h(
            "div",
            "sub",
            [hospital.city, hospital.type]
                .filter(Boolean)
                .join(" · ")
        )
    );

    if (hospital.distance_km != null) {
        container.append(
            h(
                "div",
                "dist",
                hospital.distance_km + " km away (straight line)"
            )
        );
    }

    if (hospital.address) {
        container.append(
            h("div", "", hospital.address)
        );
    }

    container.append(
        h(
            "div",
            "",
            hospital.phone
                ? "Phone: " + hospital.phone
                : "Phone: confirm with the hospital"
        )
    );

    const links = h("div", "links");

    // Hospital website
    if (hospital.website) {
        links.append(
            link(
                "Visit Hospital Website ↗",
                hospital.website,
                ""
            )
        );
    }

    // Google Maps directions
    if (
        hospital.lat != null &&
        hospital.lng != null
    ) {
        const directionsUrl =
            "https://www.google.com/maps/dir/?api=1&destination=" +
            encodeURIComponent(
                hospital.lat + "," + hospital.lng
            );

        links.append(
            link(
                "Get Directions ↗",
                directionsUrl,
                ""
            )
        );
    }

    container.append(links);

    return container;
}


/* =====================================================
   9. HOSPITAL LOADING & PAGINATION
===================================================== */

async function load(
    output,
    state,
    reset,
    request,
    emptyMessage,
    heading
) {
    if (reset) {
        state.shown = [];

        output.replaceChildren();

        if (heading) {
            output.append(
                h("div", "note", heading)
            );
        }
    }

    const oldButton = output.querySelector(".more");

    if (oldButton) {
        oldButton.remove();
    }

    const loading = h("div", "note", "Loading…");

    output.append(loading);

    try {
        const data = await request(state.shown);

        loading.remove();

        if (!data.hospitals.length) {
            output.append(
                h(
                    "div",
                    "note",
                    reset
                        ? emptyMessage
                        : "That is all the matching hospitals in this directory."
                )
            );

            return;
        }

        if (
            reset &&
            data.nearest_km > 50
        ) {
            output.append(
                h(
                    "div",
                    "note",
                    "The nearest hospital in this directory is " +
                    data.nearest_km +
                    " km away."
                )
            );
        }

        data.hospitals.forEach(hospital => {
            output.append(card(hospital));
        });

        state.shown = data.shown_ids;

        if (data.has_more) {
            const button = h(
                "button",
                "btn more",
                "Show 3 more"
            );

            button.onclick = () => {
                load(
                    output,
                    state,
                    false,
                    request,
                    emptyMessage
                );
            };

            output.append(button);

        } else {
            output.append(
                h(
                    "div",
                    "note",
                    "That is all the matching hospitals in this directory."
                )
            );
        }

    } catch (error) {
        loading.textContent = error.message;
    }
}


/* =====================================================
   10. SPECIALTY FINDER
===================================================== */

const specState = {
    shown: []
};

const nearState = {
    shown: []
};

let position = null;

$("#specBtn").onclick = () => {
    const specialty = $("#spec").value;

    load(
        $("#specOut"),
        specState,
        true,

        shownIds => post("/api/recommend", {
            specialty,
            city: $("#specCity").value,
            shown_ids: shownIds
        }),

        "No hospital in this directory lists that specialty for the chosen city.",

        "Hospitals that list " +
        specialty +
        " (not a quality ranking)."
    );
};


/* =====================================================
   11. NEARBY HOSPITALS
===================================================== */

const findNearby = () => {
    load(
        $("#nearOut"),
        nearState,
        true,

        shownIds => post("/api/nearby", {
            lat: position.latitude,
            lng: position.longitude,
            type: $("#nearType").value,
            shown_ids: shownIds
        }),

        "No hospitals with a known location were found.",

        "Straight-line distances from your location. In an emergency, call 108."
    );
};

$("#nearBtn").onclick = () => {
    const output = $("#nearOut");

    if (!navigator.geolocation) {
        output.replaceChildren(
            h(
                "div",
                "note",
                "Your browser does not support location."
            )
        );

        return;
    }

    output.replaceChildren(
        h(
            "div",
            "note",
            "Asking for your location…"
        )
    );

    navigator.geolocation.getCurrentPosition(
        coordinates => {
            position = coordinates.coords;
            findNearby();
        },

        error => {
            output.replaceChildren(
                h(
                    "div",
                    "note",
                    error.code === 1
                        ? "Location is blocked. Allow it in your browser, or use the specialty finder with a city."
                        : "Could not get your location. Try again."
                )
            );
        },

        {
            timeout: 10000,
            maximumAge: 300000
        }
    );
};


/* =====================================================
   12. LOGIN & USER ACCESS
===================================================== */

let user = null;

function showUser() {
    $("#who").textContent = user
        ? "Hi, " + user
        : "";
}

function welcome() {
    document.body.classList.add("chatting");

    if (!chat.children.length) {
        say(
            "bot",
            "Hi " +
            user +
            "! I'm SEVILI. How can I help you with hospitals, schemes or helplines in Tamil Nadu?"
        );
    }
}

fetch("/api/user")
    .then(response => response.json())
    .then(data => {
        if (!data.accounts) {
            return;
        }

        if (!data.user) {
            location.replace("/login.html");
            return;
        }

        user = data.user.username;

        showUser();
        welcome();

        $("#authBtn").hidden = false;
    })
    .catch(() => {});

$("#authBtn").onclick = async () => {
    await post("/api/logout", {}).catch(() => {});

    location.href = "/login.html";
};


/* =====================================================
   13. SPECIALIST GUIDE
===================================================== */

fetch("/specialist_guide.json")
    .then(response => response.json())
    .then(guide => {
        const select = $("#concern");

        select.append(
            new Option("Choose an area…", "")
        );

        guide.forEach((item, index) => {
            select.append(
                new Option(item.concern, index)
            );
        });

        select.onchange = () => {
            const output = $("#guideOut");

            output.replaceChildren();

            const item = guide[select.value];

            if (!item) {
                return;
            }

            output.append(
                h(
                    "p",
                    "",
                    item.concern +
                    " concerns are usually handled by: " +
                    item.label +
                    "."
                ),

                h("p", "note", item.note)
            );

            const button = h(
                "button",
                "btn",
                "Find hospitals for " +
                item.label.toLowerCase()
            );

            button.onclick = () => {
                $("#spec").value = item.specialty;

                $("#specBtn").click();

                $("#finder").scrollIntoView({
                    behavior: "smooth"
                });
            };

            output.append(
                button,

                h(
                    "p",
                    "note",
                    "Sample content for demonstration. Not medically reviewed."
                )
            );
        };
    })
    .catch(() => {
        const guide = $("#guide");

        if (guide) {
            guide.remove();
        }
    });
