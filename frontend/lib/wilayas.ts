/** Position approximative [longitude, latitude] du chef-lieu de chaque wilaya, par libellé de `ref.wilaya`.
 *  Saisie à la main pour une carte schématique : ce n'est pas un fond cartographique officiel. */
export const WILAYAS: Record<string, [number, number]> = {
  Adrar: [-0.29, 27.87], Chlef: [1.33, 36.16], Laghouat: [2.87, 33.8], "Oum El Bouaghi": [7.11, 35.87], Batna: [6.17, 35.55],
  "Béjaïa": [5.07, 36.75], Biskra: [5.73, 34.85], "Béchar": [-2.22, 31.62], Blida: [2.83, 36.47], Bouira: [3.9, 36.37],
  Tamanrasset: [5.52, 22.79], "Tébessa": [8.12, 35.4], Tlemcen: [-1.32, 34.88], Tiaret: [1.32, 35.37], "Tizi Ouzou": [4.05, 36.71],
  Alger: [3.06, 36.75], Djelfa: [3.26, 34.67], Jijel: [5.77, 36.82], "Sétif": [5.41, 36.19], "Saïda": [0.15, 34.83],
  Skikda: [6.91, 36.88], "Sidi Bel Abbès": [-0.63, 35.19], Annaba: [7.77, 36.9], Guelma: [7.43, 36.46], Constantine: [6.61, 36.36],
  "Médéa": [2.75, 36.26], Mostaganem: [0.09, 35.93], "M'Sila": [4.54, 35.7], Mascara: [0.14, 35.4], Ouargla: [5.33, 31.95],
  Oran: [-0.63, 35.7], "El Bayadh": [1.02, 33.68], Illizi: [8.48, 26.48], "Bordj Bou Arréridj": [4.76, 36.07], "Boumerdès": [3.48, 36.77],
  "El Tarf": [8.31, 36.77], Tindouf: [-8.15, 27.67], Tissemsilt: [1.81, 35.61], "El Oued": [6.86, 33.36], Khenchela: [7.14, 35.43],
  "Souk Ahras": [7.95, 36.29], Tipaza: [2.45, 36.59], Mila: [6.26, 36.45], "Aïn Defla": [1.97, 36.26], "Naâma": [-0.31, 33.27],
  "Aïn Témouchent": [-1.14, 35.3], "Ghardaïa": [3.67, 32.49], Relizane: [0.56, 35.74], Timimoun: [0.23, 29.26],
  "Bordj Badji Mokhtar": [0.95, 21.33], "Ouled Djellal": [5.07, 34.42], "Béni Abbès": [-2.17, 30.13], "In Salah": [2.48, 27.2],
  "In Guezzam": [5.77, 19.57], Touggourt: [6.06, 33.11], Djanet: [9.48, 24.55], "El M'Ghair": [5.92, 33.95], "El Meniaa": [2.88, 30.58],
};

/** Contour simplifié (longitude, latitude), sens horaire depuis le littoral ouest. */
export const CONTOUR: [number, number][] = [
  [-2.2, 35.1], [-0.6, 35.8], [1.3, 36.5], [3.1, 36.8], [5.1, 36.8], [7.0, 37.0], [8.6, 36.9], [8.3, 34.7], [7.5, 33.9],
  [9.1, 32.1], [9.9, 30.2], [9.8, 27.0], [12.0, 23.5], [7.5, 20.9], [5.8, 19.4], [3.2, 19.1], [1.2, 20.7], [-4.8, 25.0],
  [-8.7, 27.3], [-8.7, 28.7], [-5.5, 29.6], [-3.6, 30.9], [-1.2, 32.1], [-1.7, 34.5],
];
