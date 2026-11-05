export type Category = 'All objects' | 'Decor' | 'Textiles' | 'Lighting' | 'Furniture'

export interface Product {
  id: string
  name: string
  category: Category
  description: string
  material: string
  price: number
  image: string
  imageAlt: string
  colors: string[]
  label?: string
}

export const categories: Category[] = ['All objects', 'Decor', 'Textiles', 'Lighting', 'Furniture']

export const products: Product[] = [
  {
    id: 'everyday-vase',
    name: 'Everyday Ceramic Set',
    category: 'Decor',
    description:
      'Little vessels, endless possibilities. A family of handcrafted forms for your shelf, table, or favorite little corner.',
    material: 'Glazed stoneware · Natural sand',
    price: 48,
    image: '/images/vase.jpg',
    imageAlt: 'A collection of handmade ceramic vessels in natural cream and sand',
    colors: ['#d9d1c3', '#b18b6b', '#666452'],
    label: 'A LITTLE FAVORITE',
  },
  {
    id: 'linen-cushion',
    name: 'Soft Linen Pillow',
    category: 'Textiles',
    description:
      'An easy layer of texture for slow mornings, afternoon reading, and every moment in between.',
    material: 'Natural linen · Warm white',
    price: 65,
    image: '/images/cushion.jpg',
    imageAlt: 'A soft white pillow on a golden backdrop',
    colors: ['#e8e5db', '#a7aa94', '#c08366'],
  },
  {
    id: 'arc-lamp',
    name: 'Studio Floor Lamp',
    category: 'Lighting',
    description: 'The kind of soft, warm glow that turns a corner into your favorite spot.',
    material: 'Powder-coated steel · Charcoal',
    price: 129,
    image: '/images/lamp.jpg',
    imageAlt: 'A charcoal metal floor lamp against a pale wall',
    colors: ['#4e5049', '#b1b8a6'],
    label: 'NEW TO THE FAMILY',
  },
  {
    id: 'weekend-chair',
    name: 'The Weekend Chair',
    category: 'Furniture',
    description:
      'Pull up a seat. A considered silhouette, a comfortable shape, and nowhere else to be.',
    material: 'Upholstered fabric · Soft ivory',
    price: 289,
    image: '/images/chair.jpg',
    imageAlt: 'A tufted ivory accent chair with curved wooden legs',
    colors: ['#dedbca', '#929784', '#6b625a'],
  },
]

export const formatPrice = (price: number) =>
  new Intl.NumberFormat('en-AU', {
    style: 'currency',
    currency: 'AUD',
    maximumFractionDigits: 2,
    minimumFractionDigits: 0,
  }).format(price)
