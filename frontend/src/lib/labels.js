export const TYPE_LABEL = { mcq: "Multiple choice", written: "Written" };

export const mean = (list) => (list.length ? list.reduce((a, b) => a + b, 0) / list.length : 0);
