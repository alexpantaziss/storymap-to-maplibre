/* Interface strings. Code uses the English text as the key; add a language by adding a dictionary. */
(function () {
  const el = {
    // viewer
    "Home": "Αρχική", "Loading…": "Φόρτωση…", "Legend": "Υπόμνημα", "Stories": "Ιστορίες", "Read the story": "Διάβασε την ιστορία",
    "Originally published with ArcGIS StoryMaps.": "Αρχικά δημοσιεύτηκε με το ArcGIS StoryMaps.",
    "original": "πρωτότυπο", "Self-hosted with MapLibre GL, converted with storymap-to-maplibre.": "Φιλοξενείται αυτόνομα με MapLibre GL, μετατράπηκε με το storymap-to-maplibre.",
    "This map needs WebGL. Turn on hardware acceleration in your browser settings.": "Ο χάρτης χρειάζεται WebGL. Ενεργοποίησε την επιτάχυνση υλικού στις ρυθμίσεις του browser.",
    "Map not available": "Ο χάρτης δεν είναι διαθέσιμος", "Edit": "Επεξεργασία", "No stories yet.": "Δεν υπάρχουν ακόμα ιστορίες.",
    // editor
    "Cover": "Εξώφυλλο", "Text": "Κείμενο", "Image": "Εικόνα", "Video": "Βίντεο", "Embed": "Ενσωμάτωση", "Map": "Χάρτης",
    "Chart": "Γράφημα", "Table": "Πίνακας", "Gallery": "Γκαλερί", "Timeline": "Χρονολόγιο", "Separator": "Διαχωριστικό",
    "Credits": "Πηγές", "Button": "Κουμπί", "Express map": "Χάρτης σκίτσο", "Sidecar": "Sidecar",
    "Paragraph": "Παράγραφος", "Section title": "Τίτλος ενότητας", "Subtitle": "Υπότιτλος", "Small subtitle": "Μικρός υπότιτλος",
    "Quote": "Παράθεμα", "List": "Λίστα", "Numbered list": "Αριθμημένη λίστα",
    "Unsaved changes": "Μη αποθηκευμένες αλλαγές", "Bold": "Έντονα", "Italic": "Πλάγια", "Link": "Σύνδεσμος",
    "Link address (https://...)": "Διεύθυνση συνδέσμου (https://...)", "Clear formatting": "Καθαρισμός μορφοποίησης",
    "Align left": "Στοίχιση αριστερά", "Centre": "Στο κέντρο", "In the menu": "Στο μενού", "Write here…": "Γράψε εδώ…",
    "Width": "Πλάτος", "Standard": "Κανονικό", "Wide": "Φαρδύ", "Full screen": "Όλη η οθόνη", "No image": "Χωρίς εικόνα",
    "Change image…": "Αλλαγή εικόνας…", "Upload an image from your computer": "Ανέβασε εικόνα από τον υπολογιστή",
    "Caption": "Λεζάντα", "Description for screen readers (alt)": "Περιγραφή για αναγνώστες οθόνης (alt)",
    "Visible layers (the first is drawn on top):": "Επίπεδα που φαίνονται (το πρώτο ζωγραφίζεται από πάνω):",
    "Legend ": "Υπόμνημα", "View:": "Θέα:", "Whole map": "Όλος ο χάρτης", "Pick on the map…": "Διάλεξε στον χάρτη…",
    "Move the small map and keep the view": "Μετακίνησε τον μικρό χάρτη και κράτα τη θέα", "Keep this view": "Κράτα αυτή τη θέα",
    "View saved": "Η θέα αποθηκεύτηκε", "Media type": "Μέσο τύπου", "Layout": "Μορφή",
    "Text next to the media": "Κείμενο δίπλα στο μέσο", "Text over the media": "Κείμενο πάνω στο μέσο", "Slideshow": "Slideshow",
    "Slide": "Διαφάνεια", "Up": "Πάνω", "Down": "Κάτω", "Delete slide": "Διαγραφή διαφάνειας", "Delete this slide?": "Διαγραφή της διαφάνειας;",
    "Remove": "Αφαίρεση", "+ Paragraph": "+ Παράγραφος", "Media": "Μέσο", "Use a map": "Βάλε χάρτη", "Use an image": "Βάλε εικόνα",
    "+ New slide": "+ Νέα διαφάνεια", "The new slide starts with the same media as the last one": "Η νέα διαφάνεια ξεκινά με το ίδιο μέσο με την τελευταία",
    "Title": "Τίτλος", "Author": "Συντάκτης", "Summary on the home page card": "Περιγραφή στην κάρτα της αρχικής",
    "Cover video": "Βίντεο εξωφύλλου", "Change cover image…": "Αλλαγή εικόνας εξωφύλλου…",
    "This block cannot be edited here. You can move or delete it.": "Αυτό το μπλοκ δεν επεξεργάζεται από εδώ. Μπορείς να το μετακινήσεις ή να το διαγράψεις.",
    "empty": "κενό", "no caption": "χωρίς λεζάντα", "slides": "διαφάνειες", "Move up": "Μετακίνηση πάνω", "Move down": "Μετακίνηση κάτω",
    "Delete": "Διαγραφή", "Delete this block?": "Διαγραφή αυτού του μπλοκ;", "Add a block here": "Πρόσθεσε μπλοκ εδώ",
    "Sidecar (text + maps)": "Sidecar (κείμενο + χάρτες)",
    "An unsaved draft of this story was found. Continue from it?": "Βρέθηκε μη αποθηκευμένο πρόχειρο για αυτή την ιστορία. Να συνεχίσεις από εκεί;",
    "Draft": "Πρόχειρο", "A story with this address already exists.": "Υπάρχει ήδη ιστορία με αυτή τη διεύθυνση.", "(new)": "(νέα)",
    "Saving…": "Αποθήκευση…", "Edit story": "Επεξεργασία ιστορίας", "Saved. Online in 1-2 minutes.": "Αποθηκεύτηκε. Online σε 1-2 λεπτά.",
    "Error": "Σφάλμα", "GitHub refused to save": "Το GitHub αρνήθηκε την αποθήκευση", "Check the token and the settings (⚙).": "Έλεγξε το token και τις ρυθμίσεις (⚙).",
    "GitHub settings saved": "Ρυθμίσεις GitHub αποθηκεύτηκαν",
    "New images are not included in the JSON. Use “Save to GitHub” to upload them too.": "Οι νέες εικόνες δεν περιλαμβάνονται στο JSON. Για να ανέβουν μαζί, χρησιμοποίησε την «Αποθήκευση στο GitHub».",
    "There are unsaved changes (kept as a draft). Switch story?": "Υπάρχουν μη αποθηκευμένες αλλαγές (μένουν ως πρόχειρο). Αλλαγή ιστορίας;",
    "Could not load": "Σφάλμα φόρτωσης", "No maps in this site yet: convert a story with maps first.": "Δεν υπάρχουν ακόμα χάρτες στο site: μετάτρεψε πρώτα μια ιστορία με χάρτες.",
    "Edit stories": "Επεξεργασία ιστοριών", "← Stories": "← Ιστορίες", "Story": "Ιστορία", "+ New story": "+ Νέα ιστορία",
    "Refresh preview": "Ανανέωση προεπισκόπησης", "↻ Preview": "↻ Προεπισκόπηση", "Download the story file": "Κατέβασμα του αρχείου της ιστορίας",
    "Download JSON": "Λήψη JSON", "Save to GitHub": "Αποθήκευση στο GitHub", "GitHub settings": "Ρυθμίσεις GitHub", "Preview": "Προεπισκόπηση",
    "Connect to GitHub": "Σύνδεση με GitHub",
    "Saving writes straight to the repository and the change is online in 1-2 minutes. You need a fine-grained personal access token with Contents: Read and write for this repository only. The token stays in this browser.":
      "Η αποθήκευση γίνεται κατευθείαν στο αποθετήριο και η αλλαγή φαίνεται online σε 1-2 λεπτά. Χρειάζεται ένα fine-grained personal access token με δικαίωμα Contents: Read and write μόνο για αυτό το αποθετήριο. Το token μένει μόνο σε αυτόν τον browser.",
    "Account": "Λογαριασμός", "Repository": "Αποθετήριο", "Branch": "Branch", "Site folder in the repository": "Φάκελος του site στο αποθετήριο",
    "Token": "Token", "Create a token on GitHub ↗": "Δημιουργία token στο GitHub ↗", "Cancel": "Άκυρο", "Save settings": "Αποθήκευση ρυθμίσεων",
    "New story": "Νέα ιστορία", "Address (slug)": "Διεύθυνση (slug)", "Language": "Γλώσσα", "Short description (for the card)": "Σύντομη περιγραφή (για την κάρτα)",
    "Create": "Δημιουργία"
  };
  const DICTS = { el };
  const pick = l => (l || "").slice(0, 2).toLowerCase();
  window.smI18n = {
    lang: pick(document.documentElement.lang) || "en",
    uiLang: DICTS[pick(navigator.language)] ? pick(navigator.language) : "en",
    t(key, lang) { const d = DICTS[pick(lang || this.lang)]; return (d && d[key]) || key.trim(); },
    has: l => !!DICTS[pick(l)] || pick(l) === "en"
  };
})();
